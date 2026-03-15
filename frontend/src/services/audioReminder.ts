const AUDIO_REMINDER_ENABLED_KEY = "myassistant_audio_reminder_enabled";
const AUDIO_REMINDER_MIN_INTERVAL_MS = 1500;

let sharedAudioContext: AudioContext | null = null;
let lastPlayAt = 0;

const createEnvelopeCurve = (
  sampleCount: number,
  attackRatio: number,
  releaseRatio: number,
  maxGain: number,
): Float32Array => {
  const values = new Float32Array(sampleCount);

  for (let i = 0; i < sampleCount; i += 1) {
    const x = i / (sampleCount - 1);

    let env = 1;
    if (x < attackRatio) {
      const p = x / attackRatio;
      env = p * p * p;
    } else if (x > 1 - releaseRatio) {
      const p = (1 - x) / releaseRatio;
      env = p * p * p * p;
    }

    values[i] = env * maxGain;
  }

  return values;
};

const getAudioContext = (): AudioContext | null => {
  if (typeof window === "undefined") {
    return null;
  }

  const Ctx =
    window.AudioContext ||
    (window as Window & { webkitAudioContext?: typeof AudioContext })
      .webkitAudioContext;
  if (!Ctx) {
    return null;
  }

  if (!sharedAudioContext) {
    sharedAudioContext = new Ctx();
  }

  return sharedAudioContext;
};

export const isAudioReminderEnabled = (): boolean => {
  const value = localStorage.getItem(AUDIO_REMINDER_ENABLED_KEY);
  if (value === null) {
    return true;
  }
  return value === "true";
};

export const setAudioReminderEnabled = (enabled: boolean) => {
  localStorage.setItem(AUDIO_REMINDER_ENABLED_KEY, String(enabled));
};

export const unlockAudioReminder = async () => {
  const context = getAudioContext();
  if (!context) {
    return false;
  }
  if (context.state === "suspended") {
    await context.resume();
  }
  return context.state === "running";
};

export const playGentleSquareReminder = async (): Promise<boolean> => {
  if (!isAudioReminderEnabled()) {
    return false;
  }

  const nowMs = Date.now();
  if (nowMs - lastPlayAt < AUDIO_REMINDER_MIN_INTERVAL_MS) {
    return false;
  }

  const context = getAudioContext();
  if (!context) {
    return false;
  }

  if (context.state === "suspended") {
    try {
      await context.resume();
    } catch {
      return false;
    }
  }

  const now = context.currentTime;

  // 音高频率：D5 ≈ 587.33 Hz, B4 ≈ 493.88 Hz
  const freq1 = 587.33; // D5
  const freq2 = 493.88; // B4

  // 每个音的持续时间（秒），时长相同
  const noteDuration = 0.6;
  // 两个音之间的间隔
  const gap = 0.2;
  // 总播放时长（稍有余量）
  const totalDuration = noteDuration + gap + 0.1;

  // 主音量控制（0.4 避免过响）
  const masterGain = context.createGain();
  masterGain.gain.setValueAtTime(0.4, now);
  masterGain.connect(context.destination);

  // 创建两个振荡器
  const osc1 = context.createOscillator();
  const osc2 = context.createOscillator();
  osc1.type = "sine";
  osc2.type = "sine";
  osc1.frequency.setValueAtTime(freq1, now);
  osc2.frequency.setValueAtTime(freq2, now + noteDuration + gap); // 第二个音延迟 gap 开始

  // 各自的增益节点，用于包络
  const gain1 = context.createGain();
  const gain2 = context.createGain();

  // 包络函数：快速起音后平滑衰减，持续 noteDuration 秒
  const applyEnvelope = (gainNode: GainNode, startTime: number) => {
    const attackTime = 0.02; // 起音时间
    const peakGain = 0.8;
    gainNode.gain.setValueAtTime(0, startTime);
    gainNode.gain.linearRampToValueAtTime(peakGain, startTime + attackTime);
    gainNode.gain.linearRampToValueAtTime(0, startTime + noteDuration);
  };

  applyEnvelope(gain1, now);
  applyEnvelope(gain2, now + noteDuration + gap);

  // 连接
  osc1.connect(gain1);
  osc2.connect(gain2);
  gain1.connect(masterGain);
  gain2.connect(masterGain);

  // 启动与停止
  osc1.start(now);
  osc2.start(now + gap);
  osc1.stop(now + totalDuration);
  osc2.stop(now + totalDuration);

  // 清理节点
  const cleanup = () => {
    try {
      osc1.disconnect();
      osc2.disconnect();
      gain1.disconnect();
      gain2.disconnect();
      masterGain.disconnect();
    } catch {
      // ignore cleanup errors
    }
  };

  osc1.onended = cleanup;
  osc2.onended = cleanup;

  lastPlayAt = nowMs;
  return true;
};
