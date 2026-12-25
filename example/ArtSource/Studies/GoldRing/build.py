"""A tilted ring that turns around a steel post with a lamp."""
from math import tau

from studio import Shell, gold, lamp, obj, solid, spin, steel, xyz

post = Shell()
post.sweep([[xyz(r, tau*i/24, z) for i in range(24)] for r, z in [(.9, -1), (.35, -.8), (.3, .7), (.45, .8)]], steel)
post.sweep([[xyz(r, tau*i/24, z) for i in range(24)] for r, z in [(.3, .8), (.2, 1.05)]], lamp)
solid(post.finish("Post"))

pivot = obj("Pivot")
ring = Shell()
ring.ring(2, 0, .5, .3, gold)
tilted = solid(ring.finish("Ring", pivot))
tilted.rotation_euler.x = .5
spin(pivot, turns=1)
