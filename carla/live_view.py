"""Live CARLA camera in the browser (MJPEG). Run on the VM next to the CARLA server:

  python live_view.py            # serves http://localhost:8080 on the VM
  # on the Mac:  ssh -N -L 8080:localhost:8080 ubuntu@<IP>   then open http://localhost:8080

The camera follows the CARLA spectator; stage_crash.py moves the spectator to its CCTV pose,
so you see each staged crash live. This script never ticks the world, so it is safe to run
alongside stage_crash.py in synchronous mode.
"""
import io
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import carla
import numpy as np
from PIL import Image

W, H, PORT = 960, 540, 8080
latest = {"jpg": None}
lock = threading.Condition()

client = carla.Client("localhost", 2000)
client.set_timeout(30)
world = client.get_world()


def on_image(img):
    a = np.frombuffer(img.raw_data, dtype=np.uint8).reshape(img.height, img.width, 4)[:, :, 2::-1]
    buf = io.BytesIO()
    Image.fromarray(a).save(buf, format="JPEG", quality=80)
    with lock:
        latest["jpg"] = buf.getvalue()
        lock.notify_all()


def spawn_camera():
    bp = world.get_blueprint_library().find("sensor.camera.rgb")
    bp.set_attribute("image_size_x", str(W))
    bp.set_attribute("image_size_y", str(H))
    bp.set_attribute("fov", "90")
    bp.set_attribute("sensor_tick", "0.1")
    cam = world.spawn_actor(bp, world.get_spectator().get_transform())
    cam.listen(on_image)
    return cam


def follow_spectator():
    global world
    cam = spawn_camera()
    while True:
        try:
            if client.get_world().id != world.id:  # map reloaded
                world = client.get_world()
                cam = spawn_camera()
            cam.set_transform(world.get_spectator().get_transform())
        except RuntimeError:
            time.sleep(2)
            continue
        time.sleep(0.5)


PAGE = b"""<html><body style="margin:0;background:#111;display:flex;justify-content:center;align-items:center;height:100vh">
<img src="/stream" style="max-width:100%;max-height:100%"></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path != "/stream":
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(PAGE)
            return
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.end_headers()
        try:
            while True:
                with lock:
                    lock.wait(timeout=5)
                    jpg = latest["jpg"]
                if jpg:
                    self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpg + b"\r\n")
        except (BrokenPipeError, ConnectionResetError):
            pass


threading.Thread(target=follow_spectator, daemon=True).start()
print(f"live view on http://localhost:{PORT}")
ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
