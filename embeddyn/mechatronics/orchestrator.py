from __future__ import annotations

import csv
import math
from collections import defaultdict, deque
from pathlib import Path
from typing import Any, Iterable, Iterator, Mapping

from .adapters import SimulatorAdapter
from .faults import FaultInjector
from .model import Coupling, Domain, MechatronicProject, SignalKind
from .runtime import AdapterManager, CheckpointManager, EventQueue, InstanceCounter, InstanceMap, ScheduleEntry, build_scheduler
from .storage.telemetry import StructuredRecordWriter, TelemetryWriter


class CoSimulationOrchestrator:
    """Deterministic co-simulation coordinator with pluggable scheduling.

    Phase 3 adds a real multi-rate activation plan, typed event collection,
    adapter lifecycle management, and JSON checkpoints while preserving the
    Phase 1/2 API.
    """

    def __init__(self, project: MechatronicProject, adapters: Mapping[Any, SimulatorAdapter]) -> None:
        self.project = project
        self.adapters = InstanceMap(adapters)
        self.entries = self._schedule_entries()
        self.instance_domains = {entry.name: entry.domain for entry in self.entries}
        self.manager = AdapterManager(self.adapters, self.instance_domains)
        self.scheduler = build_scheduler(project.scheduler, self.entries)
        self.events = EventQueue()
        # Every published event with the instance that published it, for delivery to subscribers
        # (adapters with `receive_events`); each instance reads from its own cursor.
        self._event_log: list[tuple[str, Any]] = []
        self._event_cursor: dict[str, int] = {}
        # Events injected from outside (the Lab's frame sender), published at the next macro step.
        self._injections: deque[tuple[str, Any]] = deque()
        # Impaired media (project `media:`): noise, loss, crosstalk on event topics.
        from .comms.medium import Media
        self.media = Media(project.media, lambda name: float(self.values.get(name, 0.0) or 0.0))
        self.values: dict[str, Any] = {name: signal.initial for name, signal in project.signals.items()}
        self.history: dict[str, deque[float]] = {
            name: deque([float(signal.initial)], maxlen=self._max_delay_for(name) + 2)
            for name, signal in project.signals.items()
            if signal.kind in {SignalKind.CONTINUOUS, SignalKind.DISCRETE}
        }
        self.by_target_domain: dict[Domain, list[Coupling]] = defaultdict(list)
        # Parameter references (gain: "@motor.kt") are resolved once per run, after any overrides.
        for coupling in project.resolved_couplings():
            self.by_target_domain[project.signals[coupling.target].domain].append(coupling)
        self.current_time = 0.0
        scheduler_config = project.scheduler
        self.parallel = bool(scheduler_config.parallel) if scheduler_config is not None else False
        self._executor = None
        # Node failover (cluster runs): the placed adapters carry the cluster session, which can move the
        # instances of a node that stopped answering; the run rolls back to its last in-memory capture.
        self.failover = getattr(adapters, "failover", None)
        self._replay_until = -1.0
        self.failovers: list[dict[str, Any]] = []
        self.activation_count: InstanceCounter = InstanceCounter()
        # Signals held at a fixed value (live operator controls in the GUI).
        self.forced: dict[str, float] = {}
        # Injected faults: `values` holds what consumers see, `true_values` what was produced.
        self.faults = FaultInjector(project.faults)
        self.true_values: dict[str, float] = {name: float(self.values[name]) for name in self.faults.signals()}
        self._now = 0.0
        if self.faults.frame_signals():               # bus traffic is faulted where it crosses an adapter
            for adapter in self.adapters.values():
                attach = getattr(adapter, "attach_faults", None)
                if attach is not None:
                    attach(self.faults)

    def _schedule_entries(self) -> list[ScheduleEntry]:
        """Configured instances, adapters given without configuration (named
        after their domain), and a coupling-only slot for every domain that has
        no instance, so couplings into it are still applied each step."""
        entries: dict[str, ScheduleEntry] = {}
        for name, config in self.project.simulator_instances().items():
            if config.enabled and config.domain is not None:
                entries[name] = ScheduleEntry(name, config.domain, config.step_seconds)
        for name in self.adapters:
            if name not in entries:
                try:
                    entries[name] = ScheduleEntry(name, Domain(name))
                except ValueError as error:
                    raise ValueError(f"adapter {name!r} has no simulator instance in the project") from error
        covered = {entry.domain for entry in entries.values()}
        for domain in Domain:
            if domain not in covered and domain.value not in entries:
                entries[domain.value] = ScheduleEntry(domain.value, domain)
        return list(entries.values())

    def run(
        self,
        output_csv: Path | None = None,
        telemetry_writer: TelemetryWriter | None = None,
        checkpoint_manager: CheckpointManager | None = None,
        checkpoint_interval_seconds: float | None = None,
        resume_from: Path | None = None,
        event_writer: StructuredRecordWriter | None = None,
        bus_writer: StructuredRecordWriter | None = None,
    ) -> list[dict[str, Any]]:
        rows = list(self.iterate(telemetry_writer=telemetry_writer, checkpoint_manager=checkpoint_manager,
                                 checkpoint_interval_seconds=checkpoint_interval_seconds, resume_from=resume_from,
                                 event_writer=event_writer, bus_writer=bus_writer))
        if output_csv:
            self.write_csv(output_csv, rows)
        return rows

    def iterate(
        self,
        telemetry_writer: TelemetryWriter | None = None,
        checkpoint_manager: CheckpointManager | None = None,
        checkpoint_interval_seconds: float | None = None,
        resume_from: Path | None = None,
        event_writer: StructuredRecordWriter | None = None,
        bus_writer: StructuredRecordWriter | None = None,
    ) -> Iterator[dict[str, Any]]:
        """Run the co-simulation one macro step at a time, yielding the initial
        row and then one row per macro step. Closing the generator early stops
        every adapter, so an interactive front end can stop a run at any step.
        Signals in `self.forced` are held at their forced value throughout."""
        self._event_writer = event_writer
        self._bus_writer = bus_writer
        self.manager.start_all(self._adapter_inputs())
        try:
            if resume_from is not None:
                self.restore(CheckpointManager.load(resume_from))
            macro = self.project.step_seconds
            # Integer step index: the time of step k is k * macro, so it never accumulates rounding error
            # and a run resumed from a checkpoint lands on exactly the same times as an uninterrupted one.
            step_index = int(round(self.current_time / macro))
            macro_count = max(0, int(math.ceil((self.project.duration_seconds - self.current_time) / macro - 1e-9)))
            next_checkpoint = (
                self.current_time + checkpoint_interval_seconds
                if checkpoint_manager is not None and checkpoint_interval_seconds and checkpoint_interval_seconds > 0
                else None
            )
            if resume_from is None:                    # a checkpoint already holds the faulted values
                self._apply_faults(self.current_time)
            self._apply_forced()
            if telemetry_writer is not None:
                telemetry_writer.append(self._telemetry_row(self.current_time))
            yield self._row(self.current_time)
            failover = self._failover_plan()
            safe = self._capture(step_index) if failover else None
            next_safe = self.current_time + failover["interval_seconds"] if failover else None
            yielded_until = self.current_time
            last_index = step_index + macro_count
            while step_index < last_index:
                macro_start = self.current_time
                macro_end = min((step_index + 1) * macro, self.project.duration_seconds)
                try:
                    self._apply_forced()
                    self._drain_injections(macro_start)
                    activations = self.scheduler.activations(macro_start, macro_end)
                    if self.parallel:
                        self._activate_parallel(list(activations))
                    else:
                        for activation in activations:
                            self._activate(activation.instance or activation.domain.value, activation.domain,
                                           activation.time_seconds, activation.step_seconds)
                except Exception as error:
                    node = getattr(error, "node", None)
                    if safe is None or node is None:
                        raise
                    step_index = self._fail_over(node, error, safe, failover)
                    self._replay_until = yielded_until
                    continue
                step_index += 1
                self.current_time = macro_end
                self._apply_faults(macro_end)          # also the start of the next step
                self._commit_history()
                if failover and self.current_time + 1e-15 >= next_safe:
                    try:
                        safe = self._capture(step_index)
                    except Exception as error:         # a node died while saving its state: use the older one
                        if getattr(error, "node", None) is None:
                            raise
                        step_index = self._fail_over(error.node, error, safe, failover)
                        self._replay_until = yielded_until
                        continue
                    next_safe = self.current_time + failover["interval_seconds"]
                if self.current_time > yielded_until + 1e-15:          # replayed steps were reported already
                    yielded_until = self.current_time
                    if telemetry_writer is not None:
                        telemetry_writer.append(self._telemetry_row(self.current_time))
                    if next_checkpoint is not None and self.current_time + 1e-15 >= next_checkpoint:
                        checkpoint_manager.save(self.current_time, self.snapshot())
                        next_checkpoint += checkpoint_interval_seconds
                    yield self._row(self.current_time)
                else:
                    self.events.drain_until(self.current_time)
                if self.current_time >= self.project.duration_seconds - 1e-15:
                    break
        finally:
            self.manager.stop_all()
            if self._executor is not None:
                self._executor.shutdown(wait=False)
                self._executor = None
            if telemetry_writer is not None:
                telemetry_writer.close()
            if event_writer is not None:
                event_writer.close()
            if bus_writer is not None:
                bus_writer.close()

    def _apply_forced(self) -> None:
        for name, value in list(self.forced.items()):
            signal = self.project.signals.get(name)
            if signal is not None:
                self.values[name] = signal.clamp(float(value))

    def _apply_faults(self, now: float) -> None:
        """Switch faults on and off at a macro-step boundary and re-apply them to the true values,
        so faults also reach signals that nothing writes (and what is recorded at `now` is faulted at `now`)."""
        if not self.faults:
            return
        self._now = now
        for fault, state in self.faults.transitions(now):
            event = self.events.publish(now, f"fault.{fault.name}", {"state": state, **fault.to_dict()}, "faults")
            writer = getattr(self, "_event_writer", None)
            if writer is not None:
                writer.append({"time_seconds": event.time_seconds, "topic": event.topic, "payload": event.payload, "source": event.source})
        for name, true_value in self.true_values.items():
            self._store(name, true_value)
        if self.forced:                                # live operator controls win over faults
            self._apply_forced()

    def _store(self, name: str, value: float) -> None:
        """Set a continuous or discrete signal (already clamped) as produced; faults, if any, apply."""
        if name in self.true_values:
            self.true_values[name] = value
            value = self.project.signals[name].clamp(self.faults.apply(name, value, float(self.values[name]), self._now))
        self.values[name] = value

    def _activate(self, instance: str, domain: Domain, now: float, step_seconds: float) -> None:
        adapter = self._before_step(instance, domain, now)
        if adapter is None:
            return
        result = adapter.step(now, step_seconds, self._adapter_inputs())
        self._after_step(instance, adapter, now, result)

    def _before_step(self, instance: str, domain: Domain, now: float):
        """Couplings into the instance's domain, forced values and pending events; the adapter, if any."""
        self._now = now
        self._apply_couplings_iterative(domain)
        if self.forced:
            self._apply_forced()
        adapter = self.adapters.get(instance)
        if adapter is None:
            return None
        self._deliver_events(instance, adapter)
        return adapter

    def _activate_parallel(self, activations: list) -> None:
        """Instances due at the same instant step concurrently on the inputs from before that instant;
        their outputs are applied afterwards in schedule order, so the result does not depend on timing.
        Adapters with `step_async` (remote ones) run on their nodes; the others on a thread pool."""
        index = 0
        while index < len(activations):
            now = activations[index].time_seconds
            group = []
            while index < len(activations) and abs(activations[index].time_seconds - now) <= 1e-15:
                group.append(activations[index])
                index += 1
            if len(group) == 1:
                activation = group[0]
                self._activate(activation.instance or activation.domain.value, activation.domain,
                               activation.time_seconds, activation.step_seconds)
                continue
            ready = []
            for activation in group:
                instance = activation.instance or activation.domain.value
                adapter = self._before_step(instance, activation.domain, activation.time_seconds)
                if adapter is not None:
                    ready.append((instance, adapter, activation))
            inputs = self._adapter_inputs()
            pending: list[Any] = [None] * len(ready)
            batches: dict[Any, list[int]] = {}
            for position, (instance, adapter, activation) in enumerate(ready):
                key = getattr(adapter, "batch_key", None)
                if key is not None:                    # remote: one call per node for all its adapters
                    batches.setdefault(key, []).append(position)
            for positions in batches.values():
                first = ready[positions[0]][1]
                futures = type(first).step_batch([(ready[i][1], ready[i][2].time_seconds, ready[i][2].step_seconds,
                                                   inputs) for i in positions])
                for i, future in zip(positions, futures):
                    pending[i] = future
            for position, (instance, adapter, activation) in enumerate(ready):
                if pending[position] is not None:
                    continue
                step_async = getattr(adapter, "step_async", None)
                if step_async is not None:
                    pending[position] = step_async(activation.time_seconds, activation.step_seconds, inputs)
                else:
                    pending[position] = self._pool().submit(adapter.step, activation.time_seconds,
                                                            activation.step_seconds, inputs)
            results = _gather(pending)
            for (instance, adapter, activation), result in zip(ready, results):
                self._now = activation.time_seconds
                self._after_step(instance, adapter, activation.time_seconds, result)

    def _pool(self):
        if self._executor is None:
            from concurrent.futures import ThreadPoolExecutor
            self._executor = ThreadPoolExecutor(max_workers=max(2, min(32, len(self.adapters))),
                                                thread_name_prefix="cosim-step")
        return self._executor

    def _after_step(self, instance: str, adapter: Any, now: float, result) -> None:
        self.activation_count[instance] += 1
        for name, value in result.outputs.items():
            signal = self.project.signals.get(name)
            if signal is None:
                self.values[name] = value
            elif signal.kind is SignalKind.EVENT:
                if value is not None:
                    self._publish(now, name, value, adapter.name, instance)
            elif signal.kind is SignalKind.BUS:
                self.values[name] = value
                self._publish(now, name, value, adapter.name, instance, "_bus_writer")
            else:
                self._store(name, signal.clamp(float(value)))
        if self.forced:
            self._apply_forced()
        diagnostics = result.diagnostics or {}
        for event in diagnostics.get("events", []):
            self._publish(float(event.get("time_seconds", now)), str(event["topic"]), event.get("payload"), adapter.name, instance)

    def _publish(self, t: float, topic: str, payload: Any, source: str, instance: str,
                 writer_name: str = "_event_writer") -> None:
        """Publish an event through the topic's medium (noise, loss, crosstalk; see comms.medium)."""
        outputs = self.media.apply(t, topic, payload) if self.media else [(t, payload)]
        replaying = self.current_time + 1e-15 < self._replay_until     # already written before a failover
        writer = None if replaying else getattr(self, writer_name, None)
        for when, item in outputs:
            event = self.events.publish(when, topic, item, source)
            self._event_log.append((instance, event))
            if writer is not None:
                writer.append({"time_seconds": event.time_seconds, "topic": event.topic, "payload": event.payload,
                               "source": event.source})

    def inject(self, topic: str, payload: Any) -> None:
        """Publish an event from outside the run (thread-safe); it goes out at the start of the next
        macro step, to subscribers like any adapter's event (source "lab")."""
        self._injections.append((str(topic), payload))

    def _drain_injections(self, now: float) -> None:
        while self._injections:
            topic, payload = self._injections.popleft()
            self._publish(now, topic, payload, "lab", "lab")

    def _deliver_events(self, instance: str, adapter: Any) -> None:
        """Hand an adapter the events other instances published since its last activation."""
        deliver = getattr(adapter, "receive_events", None)
        if deliver is None:
            return
        topics = getattr(adapter, "subscribed_topics", None)
        start = self._event_cursor.get(instance, 0)
        fresh = [event for source, event in self._event_log[start:]
                 if source != instance and (topics is None or event.topic in topics)
                 and not _undelivered(event.payload)]
        self._event_cursor[instance] = len(self._event_log)
        if fresh:
            deliver(fresh)
        if len(self._event_log) > 50_000:              # drop what every subscriber has read
            readers = [self._event_cursor.get(name, 0) for name, a in self.adapters.items()
                       if getattr(a, "receive_events", None) is not None]
            done = min(readers, default=len(self._event_log))
            if done:
                del self._event_log[:done]
                self._event_cursor = {name: max(0, cursor - done) for name, cursor in self._event_cursor.items()}

    def _adapter_inputs(self) -> dict[str, Any]:
        parameters = {name: quantity.value for name, quantity in self.project.parameters.items()}
        return {**parameters, **self.values}

    def _telemetry_row(self, now: float) -> dict[str, float]:
        row: dict[str, float] = {"time": float(now)}
        for name, signal in self.project.signals.items():
            if signal.kind in {SignalKind.CONTINUOUS, SignalKind.DISCRETE}:
                row[name] = float(self.values[name])
        return row

    def _row(self, now: float) -> dict[str, Any]:
        row = {"time": now, **self.values}
        due = self.events.drain_until(now)
        if due:
            row["__events__"] = [
                {"time_seconds": e.time_seconds, "topic": e.topic, "payload": e.payload, "source": e.source}
                for e in due
            ]
        return row


    def _apply_couplings_iterative(self, target_domain: Domain) -> None:
        config = self.project.scheduler.convergence
        if not config.enabled:
            self._apply_couplings(target_domain)
            return
        couplings = self.by_target_domain.get(target_domain, [])
        if not couplings:
            return
        converged = False
        for iteration in range(1, config.max_iterations + 1):
            max_delta = 0.0
            for coupling in couplings:
                before = float(self.true_values.get(coupling.target, self.values[coupling.target]))
                source = self._delayed(coupling.source, coupling.delay_steps)
                after = self.project.signals[coupling.target].clamp(coupling.transform.apply(source))
                self._store(coupling.target, after)
                max_delta = max(max_delta, abs(after - before))
            if max_delta <= config.tolerance:
                converged = True
                break
        self.last_convergence = {"domain": target_domain.value, "iterations": iteration,
                                 "converged": converged, "max_delta": max_delta}
        if not converged and config.failure_policy == "error":
            raise RuntimeError(f"coupling convergence failed for {target_domain.value}: delta={max_delta}")

    def _apply_couplings(self, target_domain: Domain) -> None:
        for coupling in self.by_target_domain.get(target_domain, []):
            source = self._delayed(coupling.source, coupling.delay_steps)
            value = coupling.transform.apply(source)
            signal = self.project.signals[coupling.target]
            self._store(coupling.target, signal.clamp(value))

    def _delayed(self, signal: str, delay: int) -> float:
        if delay <= 0:
            return float(self.values[signal])
        history = self.history.get(signal)
        if history is None:
            raise ValueError(f"signal {signal} does not support delayed coupling history")
        if len(history) <= delay:
            return history[0]
        return list(history)[-1 - delay]

    def _commit_history(self) -> None:
        for name, history in self.history.items():
            history.append(float(self.values[name]))

    def snapshot(self) -> dict[str, Any]:
        return {
            "version": 1,
            "time_seconds": self.current_time,
            "values": dict(self.values),
            "history": {name: list(values) for name, values in self.history.items()},
            "events": self.events.snapshot(),
            "adapters": self.manager.checkpoint(),
            "activation_count": dict(self.activation_count),
            "faults": {"state": self.faults.snapshot(), "true_values": dict(self.true_values)},
        }

    def restore(self, state: Mapping[str, Any]) -> None:
        if int(state.get("version", 0)) != 1:
            raise ValueError("unsupported checkpoint version")
        self.current_time = float(state["time_seconds"])
        if not math.isfinite(self.current_time) or self.current_time < 0 or self.current_time > self.project.duration_seconds + 1e-12:
            raise ValueError("checkpoint time is outside the project duration")
        restored_values = dict(state["values"])
        unknown = set(restored_values) - set(self.values)
        if unknown:
            raise ValueError(f"checkpoint contains unknown signals: {', '.join(sorted(unknown))}")
        self.values = {name: restored_values.get(name, current) for name, current in self.values.items()}
        for name, items in dict(state.get("history", {})).items():
            if name in self.history:
                self.history[name].clear()
                self.history[name].extend(float(item) for item in items)
        self.events.restore(list(state.get("events", [])))
        self.true_values = {name: float(self.values[name]) for name in self.true_values}
        faults = dict(state.get("faults") or {})
        self.faults.restore(dict(faults.get("state") or {}))
        for name, value in dict(faults.get("true_values") or {}).items():
            if name in self.true_values:
                self.true_values[name] = float(value)
        self.manager.restore(dict(state.get("adapters", {})))
        self.activation_count = InstanceCounter({
            name: int(count) for name, count in dict(state.get("activation_count", {})).items()
        })

    # -- node failover ------------------------------------------------------------------------------------
    def _failover_plan(self) -> dict[str, Any] | None:
        """Failover settings, or None when the run has no cluster session or an adapter cannot roll back."""
        if self.failover is None:
            return None
        plan = self.failover.failover_plan(self.project.step_seconds)
        if not plan:
            return None
        cannot = [name for name, adapter in self.adapters.items()
                  if not adapter.capabilities().get("checkpoint", False)]
        if cannot:
            self.failover.note(f"failover off: {', '.join(sorted(cannot))} cannot checkpoint")
            return None
        return plan

    def _capture(self, step_index: int) -> dict[str, Any]:
        """The whole run state in memory, to roll back to when a node fails."""
        import copy
        return {"step_index": step_index, "snapshot": copy.deepcopy(self.snapshot()),
                "media": self.media.capture(), "event_log": list(self._event_log),
                "event_cursor": dict(self._event_cursor)}

    def _fail_over(self, node: str, error: Exception, safe: Mapping[str, Any], plan: Mapping[str, Any]) -> int:
        """Move the instances of `node` elsewhere, roll every adapter back to `safe`, return its step index."""
        import copy
        if len(self.failovers) >= int(plan.get("max_failovers", 3)):
            raise error
        snapshot = copy.deepcopy(safe["snapshot"])
        values = dict(snapshot["values"])
        parameters = {name: quantity.value for name, quantity in self.project.parameters.items()}
        replacements = self.failover.recover(node, {**parameters, **values})
        for name, adapter in replacements.items():
            self.adapters[name] = adapter
            self.manager.adapters[name] = adapter
            domain = self.manager._domain(name)
            adapter.prepare({"domain": domain.value if domain else None, "instance": name})
            adapter.start({**parameters, **values})
            if name not in self.manager.started:
                self.manager.started.append(name)
        self.restore(snapshot)
        self.media.rewind(safe["media"])
        self._event_log = list(safe["event_log"])
        self._event_cursor = dict(safe["event_cursor"])
        record = {"node": node, "at_seconds": self._now, "rolled_back_to": self.current_time,
                  "moved": {name: self.failover.assignments[name].node for name in replacements},
                  "error": str(error)}
        self.failovers.append(record)
        self.failover.note(record)
        return int(safe["step_index"])

    def _max_delay_for(self, signal: str) -> int:
        return max((c.delay_steps for c in self.project.couplings if c.source == signal), default=0)

    @staticmethod
    def write_csv(path: Path, rows: Iterable[Mapping[str, Any]]) -> None:
        rows = list(rows)
        path.parent.mkdir(parents=True, exist_ok=True)
        if not rows:
            path.write_text("", encoding="utf-8")
            return
        fields = list(rows[0].keys())
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)


def _gather(pending: list[Any]) -> list[Any]:
    """Every step of the group finishes (or fails) before the first error is raised, so a failover never
    restores an adapter that a node is still stepping."""
    results, first_error = [], None
    for future in pending:
        try:
            results.append(future.result())
        except Exception as error:  # noqa: BLE001
            results.append(None)
            first_error = first_error or error
    if first_error is not None:
        raise first_error
    return results


def _undelivered(payload: Any) -> bool:
    """Frames the medium lost, and CAN error frames, are in the capture but reach no receiver."""
    if not isinstance(payload, dict):
        return False
    medium = payload.get("medium")
    return bool(payload.get("error")) or bool(isinstance(medium, dict) and medium.get("lost"))
