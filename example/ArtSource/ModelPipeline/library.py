"""Names for this project's recipes. A recipe imports them from studio."""
from studio import material

gold = material("Gold | polished trim", (.84, .46, .115), metal=.9, rough=.2)
steel = material("Steel", (.122, .144, .186), metal=.83, rough=.24)
lamp = material("Lamp", (1, .6, .1), metal=.1, rough=.3, emit=6)

_solid = []


def solid(ob):
    """Ask Unity for a mesh collider on this object. StudyExtension.cs adds it."""
    _solid.append(ob.name)
    return ob


def describe(recipe):
    """Extra data for model.json. StudyExtension.cs reads it."""
    return dict(solid=_solid)
