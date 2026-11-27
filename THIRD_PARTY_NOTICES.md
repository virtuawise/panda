# Third-party software

Bambu Panda Home is not affiliated with, endorsed by or sponsored by Bambu Lab. "Bambu Lab", "Bambu Studio", "P2S" and
"AMS" are trademarks of their respective owners.

| Component | Licence | How it is used |
|---|---|---|
| [three.js](https://threejs.org) r170 (`app/static/vendor/three`) | MIT | 3D viewer in the browser; the files are copied into this repository |
| [fflate](https://github.com/101arrowz/fflate) 0.8.2 (`app/static/vendor/three/jsm/libs`) | MIT | Used by three.js' 3MF loader |
| [Bambu Studio](https://github.com/bambulab/BambuStudio) | AGPL-3.0 | **Not included in this repository.** `slicer/Dockerfile` downloads the official release from GitHub when you build the slicer image, and verifies its SHA-256 checksum. The image you build contains Bambu Studio, so its licence applies to that image if you distribute it. |
| [FastAPI](https://fastapi.tiangolo.com), uvicorn, httpx, python-multipart | MIT / BSD | Python dependencies of the app |
| [paho-mqtt](https://github.com/eclipse/paho.mqtt.python) | EPL-2.0 / EDL-1.0 | MQTT client for the printer |
| [ffmpeg](https://ffmpeg.org) | LGPL/GPL (Debian package) | Installed in the app image to turn the printer's camera stream into MJPEG |
