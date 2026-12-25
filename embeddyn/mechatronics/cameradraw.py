"""Draws the pictures of cameras.py with OpenGL, in a process of its own: a graphics driver without memory left does not raise, it ends the
process it is in, and that must not be the Lab. Run as a script, it needs only MuJoCo and NumPy.

    python cameradraw.py <model.mjb> '[["eye", 160, 120], ...]'

It answers "ready" once it has drawn a first picture. Then for each request, the number of a camera (one byte) and qpos (doubles), it writes
the picture: height * width * 3 bytes.
"""
import json
import sys


def main(path: str, cameras: list) -> None:
    out, sys.stdout = sys.stdout.buffer, sys.stderr              # nothing that a library prints may come between the pictures
    import mujoco
    import numpy as np

    model = mujoco.MjModel.from_binary_path(path)
    data = mujoco.MjData(model)
    model.vis.global_.offwidth, model.vis.global_.offheight = max(c[1] for c in cameras), max(c[2] for c in cameras)
    drawers: dict = {}

    def draw(camera: list) -> bytes:
        name, width, height = camera
        if (width, height) not in drawers:
            drawers[width, height] = mujoco.Renderer(model, height, width)
        mujoco.mj_forward(model, data)
        drawers[width, height].update_scene(data, camera=name)
        return drawers[width, height].render().tobytes()

    for camera in cameras:
        draw(camera)
    out.write(b"ready")
    out.flush()
    size = 1 + 8 * model.nq
    while len(asked := sys.stdin.buffer.read(size)) == size:
        data.qpos[:] = np.frombuffer(asked, "<f8", offset=1)
        out.write(draw(cameras[asked[0]]))
        out.flush()


if __name__ == "__main__":
    main(sys.argv[1], json.loads(sys.argv[2]))
