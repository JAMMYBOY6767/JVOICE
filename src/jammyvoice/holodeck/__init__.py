"""The Holodeck: 3D models in Edge, driven by voice and hands."""


class HoloError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message
