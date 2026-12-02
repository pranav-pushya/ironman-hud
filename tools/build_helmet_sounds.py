"""Synthesize the two original helmet cues as mono 16-bit PCM WAV assets."""
import wave
from pathlib import Path

import numpy as np


ASSETS = Path(__file__).resolve().parents[1] / "holo/helmet/assets"
RATE = 24000
DURATION = 1.4


def cue(closing):
    t = np.arange(round(DURATION * RATE)) / RATE
    timeline = t / DURATION
    rng = np.random.default_rng(71 if closing else 72)
    noise = rng.normal(0, 1, len(t))
    sound = np.zeros_like(t)

    # Servo speed rises while each set of panels unfolds, then eases to rest.
    for start, stop, pitch in [(.015,.28,138),(.18,.58,176),(.47,.89,109)]:
        if not closing:
            start, stop = 1-stop, 1-start
        u = np.clip((timeline-start)/(stop-start), 0., 1.)
        env = np.sin(np.pi*u)**2
        frequency = pitch*(1+.85*env+.12*(u if closing else 1-u))
        phase = np.cumsum(frequency)*(2*np.pi/RATE)
        sound += env*(.09*np.sin(phase)+.032*np.sin(3*phase)+.015*np.sin(7*phase))

    # Distinct ratchets for the ears, crown, jaw and the final faceplate lock.
    for position, gain in [(.07,.23),(.30,.13),(.57,.18),(.70,.22),
                           (.835,.16),(.853,.13),(.918,.41)]:
        age = t-DURATION*(position if closing else 1-position)
        elapsed = np.maximum(age, 0)
        impact = (age >= 0)*np.exp(-elapsed/.020) * (1-np.exp(-elapsed/.0007))
        sound += gain*impact*(.55*np.sin(2*np.pi*196*elapsed)+
                              .25*np.sin(2*np.pi*1310*elapsed)+.22*noise)
    age = np.maximum(t-DURATION*(.929 if closing else .004),0)
    blink = (1-np.exp(-age/.01))*np.exp(-age/.052)
    sound += .085*blink*np.sin(2*np.pi*(688*age+(1190 if closing else -820)*age**2))
    sound *= np.clip((DURATION-t)/.025, 0, 1)
    return np.rint(np.clip(sound, -.8, .8)*32767).astype("<i2")


if __name__ == "__main__":
    for filename, closing in [("deploy.wav", True), ("retract.wav", False)]:
        with wave.open(str(ASSETS / filename), "wb") as stream:
            stream.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
            stream.writeframes(cue(closing).tobytes())
