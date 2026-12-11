import { useEffect, useRef, useState } from "react";
import { AUDIO_BYTES, AUDIO_MIME, spokenAudio, transcribeAudio, voiceEnabled, voiceReady } from "../lib/voice";

type Phase = "idle" | "permission" | "recording" | "ready" | "transcribing";
type Timing = { model: string; ms: number };

function clearMedia(element: HTMLAudioElement | null) {
  if (!element?.hasAttribute("src")) return;
  element.pause();
  element.removeAttribute("src");
  element.load();
}

export function useAssistantVoice(fill: (text: string) => void, focusDraft: () => void) {
  const enabled = voiceEnabled();
  const [available, setAvailable] = useState(false);
  const [phase, setPhase] = useState<Phase>("idle");
  const [playing, setPlaying] = useState<"off" | "loading" | "ready">("off");
  const [auto, setAuto] = useState(false);
  const autoRef = useRef(false);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  const [captureMs, setCaptureMs] = useState<number>();
  const [stt, setStt] = useState<Timing>();
  const [tts, setTts] = useState<Timing>();
  const [failure, setFailure] = useState<"captura" | "STT" | "TTS">();
  const preview = useRef<HTMLAudioElement>(null);
  const reply = useRef<HTMLAudioElement>(null);
  const stopButton = useRef<HTMLButtonElement>(null);
  const recordButton = useRef<HTMLButtonElement>(null);
  const transcribeButton = useRef<HTMLButtonElement>(null);
  const cap = useRef<{ epoch:number; stream?:MediaStream; recorder?:MediaRecorder; blob?:Blob; url?:string; timer?:number;
    request?:AbortController; started?:number; asking?:boolean }>({epoch:0});
  const play = useRef<{epoch:number; request?:AbortController; url?:string}>({epoch:0});

  function closeCapture() {
    const old = cap.current;
    cap.current = {epoch:old.epoch+1};
    old.request?.abort();
    window.clearTimeout(old.timer);
    if (old.recorder?.state === "recording") old.recorder.stop();
    old.stream?.getTracks().forEach(track=>track.stop());
    clearMedia(preview.current);
    if (old.url) URL.revokeObjectURL(old.url);
  }
  function closeReply() {
    const old = play.current;
    play.current = {epoch:old.epoch+1};
    old.request?.abort();
    clearMedia(reply.current);
    if (old.url) URL.revokeObjectURL(old.url);
  }
  useEffect(() => {
    if (!enabled) return;
    const gate = new AbortController();
    voiceReady(gate.signal).then(value => { if (!gate.signal.aborted) setAvailable(value); })
      .catch(() => { if (!gate.signal.aborted) setAvailable(false); });
    return () => { gate.abort();closeCapture();closeReply(); };
  }, [enabled]);

  function stopSpeaking() { closeReply(); setPlaying("off"); }
  function cancelCapture() { closeCapture(); setPhase("idle"); }
  function reset() {
    cancelCapture(); stopSpeaking(); setStatus(""); setError(""); setFailure(undefined);
    setCaptureMs(undefined); setStt(undefined); setTts(undefined);
  }
  function cancelWithFocus() { cancelCapture();setStatus("Grabación descartada.");queueMicrotask(()=>recordButton.current?.focus()); }
  function stopRecording() {
    const run = cap.current;
    if (run.recorder?.state === "recording") run.recorder.stop();
    run.stream?.getTracks().forEach(track=>track.stop());
    window.clearTimeout(run.timer);
  }
  async function startRecording() {
    if (!available || cap.current.asking || cap.current.recorder?.state === "recording") return;
    setError(""); setFailure(undefined); setCaptureMs(undefined); setStt(undefined);
    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder?.isTypeSupported(AUDIO_MIME)) {
      setFailure("captura");setError("No hay micrófono WebM/Opus disponible. Usá Chrome local o escribí la consulta.");return;
    }
    stopSpeaking(); cancelCapture();
    const run = cap.current;
    run.asking = true; setPhase("permission"); setStatus("Esperando permiso del micrófono…");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({audio:true,video:false});
      if (cap.current !== run) { stream.getTracks().forEach(track=>track.stop());return; }
      run.stream = stream;
      const recorder = new MediaRecorder(stream,{mimeType:AUDIO_MIME});
      run.recorder = recorder;
      const chunks: Blob[] = [];
      recorder.addEventListener("dataavailable", event=>{ if (event.data.size) chunks.push(event.data); });
      recorder.addEventListener("error",()=>{
        if (cap.current !== run) return;
        cancelCapture(); setStatus("Micrófono apagado."); setFailure("captura");
        setError("No se pudo grabar la consulta."); recordButton.current?.focus();
      });
      recorder.addEventListener("stop",()=>{
        if (cap.current !== run) return;
        stream.getTracks().forEach(track=>track.stop()); run.stream=undefined; run.recorder=undefined;
        const blob = new Blob(chunks,{type:AUDIO_MIME});
        setCaptureMs(Math.round(performance.now()-(run.started ?? performance.now())));
        if (blob.size === 0 || blob.size > AUDIO_BYTES) {
          setPhase("idle"); setStatus("Micrófono apagado."); setFailure("captura");setError("Audio vacío o superior al límite de 4 MiB.");
          return;
        }
        run.blob=blob; run.url=URL.createObjectURL(blob);
        if (preview.current) preview.current.src=run.url;
        setPhase("ready"); setStatus("Micrófono apagado. Podés escuchar o transcribir la grabación.");
        requestAnimationFrame(()=>transcribeButton.current?.focus());
      },{once:true});
      run.started=performance.now(); recorder.start(); run.asking=false;
      run.timer=window.setTimeout(stopRecording,25000);
      setPhase("recording");setStatus("Grabando. Pulsá Detener grabación al terminar.");
      requestAnimationFrame(()=>stopButton.current?.focus());
    } catch (err) {
      if (cap.current !== run) return;
      cancelCapture();setStatus("Micrófono apagado.");setFailure("captura");
      setError(err instanceof DOMException && err.name === "NotAllowedError" ? "Permití el micrófono en Chrome o escribí tu consulta." : "No se pudo abrir el micrófono.");
    }
  }
  async function transcribe() {
    const run=cap.current;
    if (!run.blob || run.request) return;
    stopSpeaking(); preview.current?.pause();
    const request=new AbortController();run.request=request;
    setPhase("transcribing");setError("");setFailure(undefined);setStatus("Transcribiendo la grabación…");
    try {
      const result=await transcribeAudio(run.blob,request.signal);
      if (run !== cap.current) return;
      setStt(result);
      if (!result.text.trim()) throw new Error("No encontré voz reconocible. Grabá de nuevo o escribí tu consulta.");
      fill(result.text);
      setStatus("Transcripción lista. Revisá y corregí el texto antes de enviarlo."); focusDraft();
    } catch (err) {
      if (run !== cap.current) return;
      setFailure("STT");setError(err instanceof Error ? err.message : "No se pudo transcribir.");setStatus("");
    } finally {
      if (run === cap.current) { run.request=undefined;setPhase("ready"); }
    }
  }
  async function speak(token: string) {
    if (!available || cap.current.asking || cap.current.recorder?.state === "recording" || cap.current.request) return;
    preview.current?.pause(); stopSpeaking(); setError(""); setFailure(undefined); setTts(undefined);
    const run=play.current;
    const request=new AbortController();run.request=request;
    setPlaying("loading"); setStatus("Preparando la lectura…");
    try {
      const result=await spokenAudio(token,request.signal);
      if (run!==play.current || !reply.current) return;
      setTts({model:result.model,ms:result.ms});
      run.url=URL.createObjectURL(result.blob);reply.current.src=run.url;
      setPlaying("ready");setStatus("Lectura disponible.");
      try { await reply.current.play(); } catch {
        if (run===play.current) setStatus("Pulsá Reproducir en el control de audio para escuchar.");
      }
    } catch (err) {
      if (run!==play.current) return;
      setPlaying("off");setStatus("");setFailure("TTS");setError(err instanceof Error ? err.message : "No se pudo leer la respuesta.");
    } finally { if (run===play.current) run.request=undefined; }
  }
  return { enabled, available, phase, playing, auto, autoRef, changeAuto(value:boolean){autoRef.current=value;setAuto(value);},
    status,error,captureMs,stt,tts,failure,preview,reply,stopButton,recordButton,transcribeButton,
    startRecording,stopRecording,cancelWithFocus,cancelCapture,reset,transcribe,speak,stopSpeaking };
}

type Voice = ReturnType<typeof useAssistantVoice>;

export function AssistantVoiceControls({voice, busy}: {voice:Voice; busy:boolean}) {
  if (!voice.enabled) return null;
  if (!voice.available) return <p className="text-sm text-muted">Si la voz local no está disponible, podés usar el asistente por texto.</p>;
  const phase = voice.phase;
  return (
    <fieldset className="rounded-md border border-line p-3 space-y-2">
      <legend className="px-1 font-semibold">Voz local experimental</legend>
      <div className="flex flex-wrap gap-2">
        <button ref={voice.recordButton} type="button" className="btn-secondary min-h-[44px]" disabled={busy || phase!=="idle"} onClick={voice.startRecording}>Grabar consulta</button>
        {phase==="recording" && <button ref={voice.stopButton} type="button" className="btn-primary min-h-[44px]" onClick={voice.stopRecording}>Detener grabación</button>}
        {phase!=="idle" && <button type="button" className="btn-secondary min-h-[44px]" onClick={voice.cancelWithFocus}>Descartar grabación</button>}
        {phase==="ready" && <button ref={voice.transcribeButton} type="button" className="btn-primary min-h-[44px]" disabled={busy} onClick={voice.transcribe}>Transcribir grabación</button>}
      </div>
      <audio ref={voice.preview} controls controlsList="nodownload" aria-label="Escuchar la grabación" hidden={phase!=="ready"} className="w-full max-w-md" onPlay={voice.stopSpeaking} />
      <label className="flex min-h-[44px] items-center gap-2 text-sm"><input type="checkbox" checked={voice.auto} onChange={event=>voice.changeAuto(event.target.checked)} />Leer automáticamente las respuestas</label>
      <p role="status" aria-live="polite" className="text-sm">{voice.status || "Grabá una consulta o escribila. El texto transcrito no se envía solo."}</p>
      {voice.error && <p role="alert" className="field-error">{voice.error}</p>}
      <audio ref={voice.reply} controls controlsList="nodownload" aria-label="Audio de la respuesta" hidden={voice.playing!=="ready"} className="w-full max-w-md" onPlay={()=>voice.preview.current?.pause()} />
      {voice.playing!=="off" && <div className="flex flex-wrap gap-2">
        {voice.playing==="ready" && <button type="button" className="btn-secondary min-h-[44px]" onClick={()=>voice.reply.current?.pause()}>Pausar respuesta</button>}
        <button type="button" className="btn-secondary min-h-[44px]" onClick={voice.stopSpeaking}>Detener lectura</button>
      </div>}
    </fieldset>
  );
}

export function VoiceDiagnostic({voice}: {voice:Voice}) {
  if (!voice.enabled || (!voice.stt && !voice.tts && voice.captureMs === undefined && !voice.failure)) return null;
  return <details open className="card mt-3"><summary className="cursor-pointer font-semibold">Diagnóstico de voz local</summary>
    <dl className="space-y-1 text-sm">
      <div><dt>Captura</dt><dd>{voice.captureMs ?? "—"} ms</dd></div>
      <div><dt>STT</dt><dd>{voice.stt ? `${voice.stt.model} · ${voice.stt.ms} ms` : "—"}</dd></div>
      <div><dt>TTS</dt><dd>{voice.tts ? `${voice.tts.model} · ${voice.tts.ms} ms` : "—"}</dd></div>
      {voice.failure && <div><dt>Error de etapa</dt><dd>{voice.failure}</dd></div>}
    </dl><p className="text-sm text-muted">Solo métricas; sin audio ni transcripción en el diagnóstico.</p>
  </details>;
}
