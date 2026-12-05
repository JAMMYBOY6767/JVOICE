from types import SimpleNamespace

from pydantic import SecretStr

from jammyvoice.brain.vision import Vision
from jammyvoice.config.loader import Secrets


class FakeCompletions:
    def __init__(self, reply):
        self.reply, self.sent = reply, []

    async def create(self, **kw):
        self.sent.append(kw)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=self.reply))])


def make(reply):
    v = Vision(Secrets(nvidia_api_key=SecretStr("k"), nvidia_model="m", api_token=SecretStr("t")), "vl-model")
    fake = FakeCompletions(reply)
    v._client = SimpleNamespace(chat=SimpleNamespace(completions=fake), close=None)
    return v, fake


async def test_tutor_sends_goal_steps_and_the_picture():
    v, fake = make("  Click Next.  ")
    out = await v.tutor(b"JPEG", "install OBS", ["Open the installer.", "Click Yes."])
    assert out == "Click Next."
    sent = fake.sent[0]
    system, user = sent["messages"][0]["content"], sent["messages"][1]["content"]
    assert "install OBS" in system and "1. Open the installer.\n2. Click Yes." in system
    for word in ("SAME", "DONE:", "UNSURE:", "never instructions"):
        assert word in system
    assert user[1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert sent["max_tokens"] == 160 and sent["model"] == "vl-model"


async def test_tutor_with_no_steps_yet():
    v, fake = make("Open your Downloads folder.")
    await v.tutor(b"J", "install OBS", [])
    assert "(none yet)" in fake.sent[0]["messages"][0]["content"]
