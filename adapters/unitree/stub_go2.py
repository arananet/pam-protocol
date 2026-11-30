"""A stand-in for a Unitree Go2, for tests only.

It is built on the vendor's own classes: the RPC Server from
unitree_sdk2py for the "sport" and "videohub" services, and a
ChannelPublisher for SportModeState_. So the vendor's client and this
stand-in exchange real DDS messages in the vendor's formats. It is not
a robot: it reports the velocity it was last commanded, times a gain.
"""
import json, threading, time

from unitree_sdk2py.core.channel import ChannelPublisher
from unitree_sdk2py.go2.sport import sport_api
from unitree_sdk2py.go2.video import video_api
from unitree_sdk2py.idl.default import unitree_go_msg_dds__SportModeState_
from unitree_sdk2py.idl.unitree_go.msg.dds_ import SportModeState_
from unitree_sdk2py.rpc.server import Server

class _Service(Server):
    def __init__(self, name, version, handlers, binary=None):
        super().__init__(name)
        self._version, self._handlers, self._binary = version, handlers, binary or {}

    def Init(self):
        # The SDK's Server (commit 814556d) creates its set of binary API ids as a dict and then
        # calls .add on it, so no binary handler can be registered. Give it the set it meant.
        self._Server__apiBinarySet = set()
        self._SetApiVersion(self._version)
        for api_id, fn in self._handlers.items():
            self._RegistHandler(api_id, fn, 0)
        for api_id, fn in self._binary.items():
            self._RegistBinaryHandler(api_id, fn, 0)

class StubGo2:
    IMAGE = b"\xff\xd8\xff\xe0 stand-in jpeg from the Go2 front camera"

    def __init__(self, topic="rt/sportmodestate", rate_hz=40):
        self.gain = 1.0                # measured speed = commanded speed x gain
        self.stop_code = 0             # what StopMove answers
        self.telemetry = True          # False: the robot goes silent
        self.commanded, self.position = [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]
        self.moves, self.stops, self.damps = [], 0, 0
        self.lock = threading.Lock()

        def move(parameter):
            p = json.loads(parameter)
            with self.lock:
                self.commanded = [p["x"], p["y"], p["z"]]
                self.moves.append(tuple(self.commanded))
            return 0, ""
        def stop(parameter):
            with self.lock:
                self.stops += 1
                if self.stop_code == 0:
                    self.commanded = [0.0, 0.0, 0.0]
            return self.stop_code, ""
        def damp(parameter):
            with self.lock:
                self.damps += 1
                self.commanded = [0.0, 0.0, 0.0]
            return 0, ""

        self.sport = _Service(sport_api.SPORT_SERVICE_NAME, sport_api.SPORT_API_VERSION, {
            sport_api.SPORT_API_ID_MOVE: move, sport_api.SPORT_API_ID_STOPMOVE: stop,
            sport_api.SPORT_API_ID_DAMP: damp})
        self.video = _Service(video_api.VIDEO_SERVICE_NAME, video_api.VIDEO_API_VERSION, {},
                              {video_api.VIDEO_API_ID_GETIMAGESAMPLE: lambda b: (0, list(self.IMAGE))})
        for service in (self.sport, self.video):
            service.Init()
            service.Start()
        self.pub = ChannelPublisher(topic, SportModeState_)
        self.pub.Init()
        self.running, self.period = True, 1.0 / rate_hz
        threading.Thread(target=self._publish, daemon=True).start()

    def _publish(self):
        while self.running:
            with self.lock:
                vx, vy = self.commanded[0] * self.gain, self.commanded[1] * self.gain
                self.position[0] += vx * self.period
                self.position[1] += vy * self.period
                position, alive = list(self.position), self.telemetry
            if alive:
                msg = unitree_go_msg_dds__SportModeState_()
                msg.velocity[0], msg.velocity[1] = vx, vy
                msg.position[0], msg.position[1] = position[0], position[1]
                self.pub.Write(msg)
            time.sleep(self.period)

    def reset(self):
        with self.lock:
            self.gain, self.stop_code, self.telemetry = 1.0, 0, True
            self.commanded, self.position = [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]
            self.moves, self.stops, self.damps = [], 0, 0
