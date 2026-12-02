"""Local Windows speech input. All recognizer objects live on one COM thread."""
from collections import deque
from contextlib import ExitStack
from ctypes import byref, windll
from ctypes.wintypes import MSG
from _ctypes import COMError
from threading import Event, Thread
from time import perf_counter

from .model import Trigger


def listen(stop, heard, ready, wave_file=None):
    """Recognize a single command on the default microphone or a test WAV."""
    from comtypes.client import CreateObject, GetEvents

    recognizer = CreateObject("SAPI.SpInprocRecognizer")
    from comtypes.gen import SpeechLib as sapi

    class SpeechEvents:
        def Recognition(self, this, stream_number, position, kind, result):
            phrase = result.PhraseInfo
            if phrase.GetText().strip().casefold() == "jarvis" and phrase.Rule.Confidence >= 0:
                heard()

        def EndStream(self, this, stream_number, position, released):
            if wave_file is None and not stop.is_set():
                print("Jarvis microphone stream ended. J and the earcup gesture are available.", flush=True)
            stop.set()

    with ExitStack() as resources:
        if wave_file is None:
            source = CreateObject("SAPI.SpMMAudioIn")
        else:
            source = CreateObject("SAPI.SpFileStream")
            source.Open(str(wave_file), sapi.SSFMOpenForRead)
            resources.callback(source.Close)
        recognizer.AudioInputStream = source
        context = recognizer.CreateRecoContext()
        context.EventInterests = sapi.SRERecognition | sapi.SREStreamEnd
        grammar = context.CreateGrammar(1)
        rule = grammar.Rules.Add("WakeWord", sapi.SRATopLevel | sapi.SRADynamic, 1)
        rule.InitialState.AddWordTransition(None, "Jarvis", " ", sapi.SGLexical, "", 0, None, 1.)
        grammar.Rules.Commit()
        events = GetEvents(context, SpeechEvents(), sapi._ISpeechRecoContextEvents)
        resources.callback(events.disconnect)
        grammar.CmdSetRuleState("WakeWord", sapi.SGDSActive)
        resources.callback(grammar.CmdSetRuleState, "WakeWord", sapi.SGDSInactive)
        ready()
        msg = MSG()
        while not stop.wait(.025):
            while windll.user32.PeekMessageW(byref(msg), None, 0, 0, 1):
                windll.user32.TranslateMessage(byref(msg))
                windll.user32.DispatchMessageW(byref(msg))


class JarvisVoice:
    def __init__(self):
        self.stop = Event()
        self.pending = deque(maxlen=1)
        self.thread = Thread(target=self._run, name="helmet-speech", daemon=True)
        self.thread.start()

    def _run(self):
        try:
            import comtypes
            comtypes.CoInitialize()
            try:
                listen(self.stop, lambda: self.pending.append(perf_counter()),
                       lambda: print('Microphone ready. Say "Jarvis" to toggle the helmet.', flush=True))
            finally:
                comtypes.CoUninitialize()
        except (COMError, ImportError, OSError, RuntimeError) as error:
            print(f"Jarvis voice unavailable: {error}. J and the earcup gesture are available.", flush=True)

    def poll(self, now):
        try:
            detected = self.pending.popleft()
        except IndexError:
            return None
        if now-detected <= .80:
            return Trigger.VOICE
        return None

    def close(self):
        self.stop.set()
        self.thread.join(timeout=3)
