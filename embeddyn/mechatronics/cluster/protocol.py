"""Wire protocol of an embeddyn cluster node: protobuf messages and the gRPC service `embeddyn.cluster.v1.Node`.

The messages are built from a descriptor at import time, so only `protobuf` and `grpcio` are needed (no generated
stubs). `PROTO_TEXT` is the same schema as a .proto file (written to `cluster.proto` next to this module by
`python -m embeddyn.mechatronics.cluster.protocol`), so nodes and clients in other languages can be generated from it.

Signal values cross the wire as `map<string, double>` when they are numbers and as one JSON object otherwise
(event payloads, bus frames). A step sends only the inputs that changed since the previous step of the same adapter
(`full` marks a complete set); the node keeps the last set per adapter.
"""
from __future__ import annotations

import json
import math
from typing import Any, Mapping

PACKAGE = "embeddyn.cluster.v1"
SERVICE = f"{PACKAGE}.Node"
PROTOCOL_VERSION = 1

PROTO_TEXT = '''syntax = "proto3";
package embeddyn.cluster.v1;

message GpuInfo {
  int32 index = 1;
  string name = 2;
  string uuid = 3;
  int64 memory_total = 4;
  int64 memory_used = 5;
  int32 utilization = 6;
  string compute_capability = 7;
}

message InfoRequest {}

message NodeInfo {
  string name = 1;
  string hostname = 2;
  int32 protocol = 3;
  string version = 4;
  int32 cpus = 5;
  int64 memory_total = 6;
  int64 memory_available = 7;
  repeated GpuInfo gpus = 8;
  repeated string simulators = 9;
  repeated string labels = 10;
  int32 adapters = 11;
  double load = 12;
}

message OpenRequest {
  string module = 1;
  string class_name = 2;
  string kwargs_json = 3;
  int32 gpu = 4;            // -1: no GPU, otherwise the node's GPU index
  bool isolate = 5;         // run the adapter in its own process on the node
  string name = 6;
  string session = 7;       // groups the adapters of one run; Close(session) drops them all
}

message OpenReply {
  string handle = 1;
  string name = 2;
  string capabilities_json = 3;
  string events_json = 4;   // {"receive": bool, "topics": [...] or null}: what the adapter subscribes to
}

message CallRequest {
  string handle = 1;
  string command = 2;       // prepare, start, stop, checkpoint, restore, health, capabilities
  string payload_json = 3;
}

message CallReply {
  string result_json = 1;
}

message StepRequest {
  string handle = 1;
  double time_seconds = 2;
  double step_seconds = 3;
  map<string, double> inputs = 4;
  string inputs_json = 5;   // values that are not numbers
  bool full = 6;            // the inputs are the complete set, not changes
  repeated string removed = 7;
  string events_json = 8;   // events for the adapter, delivered before it steps
}

message StepReply {
  map<string, double> outputs = 1;
  string outputs_json = 2;
  string diagnostics_json = 3;
  double wall_seconds = 4;  // time the adapter itself took on the node
}

message StepBatch {
  repeated StepRequest steps = 1;
}

message StepBatchReply {
  repeated StepReply steps = 1;
}

message FileChunk {
  string digest = 1;        // sha256 of the whole file
  string name = 2;
  bytes data = 3;
  bool last = 4;
}

message FileReply {
  string path = 1;          // where the node keeps the file
}

message HasFileRequest {
  string digest = 1;
  string name = 2;
}

message CloseRequest {
  string handle = 1;
  string session = 2;
}

message CloseReply {
  int32 closed = 1;
}

service Node {
  rpc Info(InfoRequest) returns (NodeInfo);
  rpc Open(OpenRequest) returns (OpenReply);
  rpc Call(CallRequest) returns (CallReply);
  rpc Step(StepRequest) returns (StepReply);
  rpc StepMany(StepBatch) returns (StepBatchReply);          // several adapters of this node, in parallel
  rpc StepStream(stream StepRequest) returns (stream StepReply);
  rpc StepManyStream(stream StepBatch) returns (stream StepBatchReply);  // what runs use: one stream per node
  rpc HasFile(HasFileRequest) returns (FileReply);           // empty path: not cached
  rpc PutFile(stream FileChunk) returns (FileReply);
  rpc Close(CloseRequest) returns (CloseReply);
}
'''


def _build_messages() -> dict[str, type]:
    from google.protobuf import descriptor_pb2, descriptor_pool, message_factory

    F = descriptor_pb2.FieldDescriptorProto
    scalar = {"double": F.TYPE_DOUBLE, "int32": F.TYPE_INT32, "int64": F.TYPE_INT64, "bool": F.TYPE_BOOL,
              "string": F.TYPE_STRING, "bytes": F.TYPE_BYTES}
    file = descriptor_pb2.FileDescriptorProto(name="embeddyn/cluster/v1/cluster.proto", package=PACKAGE,
                                              syntax="proto3")
    # Parse the message blocks of PROTO_TEXT (a small subset: scalars, repeated, map<string,double>, messages).
    import re
    for block in re.finditer(r"message (\w+) \{(?:\}|(.*?)\n\})", PROTO_TEXT, re.S):
        name, body = block.group(1), block.group(2) or ""
        message = file.message_type.add(name=name)
        for line in body.splitlines():
            line = line.split("//")[0].strip().rstrip(";")
            if not line:
                continue
            match = re.match(r"(repeated )?(map<string, double>|\w+) (\w+) = (\d+)", line)
            if not match:
                raise ValueError(f"cannot parse proto line: {line}")
            repeated, type_name, field_name, number = match.groups()
            field = message.field.add(name=field_name, number=int(number))
            if type_name.startswith("map<"):
                entry = message.nested_type.add(name="".join(p.capitalize() for p in field_name.split("_")) + "Entry")
                entry.options.map_entry = True
                entry.field.add(name="key", number=1, type=F.TYPE_STRING, label=F.LABEL_OPTIONAL)
                entry.field.add(name="value", number=2, type=F.TYPE_DOUBLE, label=F.LABEL_OPTIONAL)
                field.label = F.LABEL_REPEATED
                field.type = F.TYPE_MESSAGE
                field.type_name = f".{PACKAGE}.{name}.{entry.name}"
                continue
            field.label = F.LABEL_REPEATED if repeated else F.LABEL_OPTIONAL
            if type_name in scalar:
                field.type = scalar[type_name]
            else:
                field.type = F.TYPE_MESSAGE
                field.type_name = f".{PACKAGE}.{type_name}"
    pool = descriptor_pool.DescriptorPool()
    pool.Add(file)
    classes = {}
    for message in file.message_type:
        descriptor = pool.FindMessageTypeByName(f"{PACKAGE}.{message.name}")
        classes[message.name] = message_factory.GetMessageClass(descriptor)
    return classes


MESSAGES = _build_messages()
GpuInfo = MESSAGES["GpuInfo"]
InfoRequest = MESSAGES["InfoRequest"]
NodeInfo = MESSAGES["NodeInfo"]
OpenRequest = MESSAGES["OpenRequest"]
OpenReply = MESSAGES["OpenReply"]
CallRequest = MESSAGES["CallRequest"]
CallReply = MESSAGES["CallReply"]
StepRequest = MESSAGES["StepRequest"]
StepReply = MESSAGES["StepReply"]
StepBatch = MESSAGES["StepBatch"]
StepBatchReply = MESSAGES["StepBatchReply"]
FileChunk = MESSAGES["FileChunk"]
FileReply = MESSAGES["FileReply"]
HasFileRequest = MESSAGES["HasFileRequest"]
CloseRequest = MESSAGES["CloseRequest"]
CloseReply = MESSAGES["CloseReply"]

# method name -> (request class, reply class, request streaming, reply streaming)
METHODS: dict[str, tuple[type, type, bool, bool]] = {
    "Info": (InfoRequest, NodeInfo, False, False),
    "Open": (OpenRequest, OpenReply, False, False),
    "Call": (CallRequest, CallReply, False, False),
    "Step": (StepRequest, StepReply, False, False),
    "StepMany": (StepBatch, StepBatchReply, False, False),
    "StepStream": (StepRequest, StepReply, True, True),
    "StepManyStream": (StepBatch, StepBatchReply, True, True),
    "HasFile": (HasFileRequest, FileReply, False, False),
    "PutFile": (FileChunk, FileReply, True, False),
    "Close": (CloseRequest, CloseReply, False, False),
}


def method_path(name: str) -> str:
    return f"/{SERVICE}/{name}"


def dumps(value: Any) -> str:
    return "" if value is None else json.dumps(value, separators=(",", ":"), default=_json_default)


def loads(text: str) -> Any:
    return None if not text else json.loads(text, object_hook=_json_object)


def _json_object(value: dict) -> Any:
    if len(value) == 1 and "__bytes__" in value:
        return bytes.fromhex(value["__bytes__"])
    return value


def _json_default(value: Any) -> Any:
    tolist = getattr(value, "tolist", None)          # numpy arrays and scalars
    if tolist is not None:
        return tolist()
    if isinstance(value, (set, tuple)):
        return list(value)
    if isinstance(value, (bytes, bytearray)):
        return {"__bytes__": bytes(value).hex()}
    return str(value)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def split_values(values: Mapping[str, Any]) -> tuple[dict[str, float], dict[str, Any]]:
    """Numbers for the double map, everything else (bools, events, NaN) for JSON."""
    numbers: dict[str, float] = {}
    other: dict[str, Any] = {}
    for key, value in values.items():
        if _is_number(value):
            numbers[key] = float(value)
        else:
            other[key] = value
    return numbers, other


def join_values(numbers: Mapping[str, float], other_json: str) -> dict[str, Any]:
    result: dict[str, Any] = dict(numbers)
    extra = loads(other_json)
    if extra:
        result.update(extra)
    return result


def event_dicts(events) -> list[dict[str, Any]]:
    return [{"time_seconds": e.time_seconds, "sequence": e.sequence, "topic": e.topic, "payload": e.payload,
             "source": e.source} for e in events]


def event_objects(items) -> list[Any]:
    from ..runtime.events import RuntimeEvent
    return [RuntimeEvent(float(i["time_seconds"]), int(i.get("sequence", 0)), str(i["topic"]), i.get("payload"),
                         i.get("source")) for i in items or ()]


def write_proto_file(path: str | None = None) -> str:
    from pathlib import Path
    target = Path(path) if path else Path(__file__).with_name("cluster.proto")
    target.write_text(PROTO_TEXT, encoding="utf-8")
    return str(target)


if __name__ == "__main__":
    print(write_proto_file())
