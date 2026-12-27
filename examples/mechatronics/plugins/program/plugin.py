"""A simulation program as a part: an example of a plugin that adds a simulator."""


def setup(plugin):
    from . import engine
    engine.patience = lambda: plugin.setting("patience")
    plugin.backend("engine:Program", "Simulation program", id="program", domain="thermal",
                   description="Your own program, in any language: it gets the inputs as a line of numbers and answers with the outputs")
