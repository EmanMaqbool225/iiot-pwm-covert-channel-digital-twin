import numpy as np
from scipy import signal
import matplotlib.pyplot as plt

# 1. إعدادات الزمن والمحاكاة (10 ثوانٍ بمعدل أخذ عينات 1000 هرتز)
fs = 1000  # Sampling rate (Hz)
duration = 10.0
t = np.linspace(0, duration, int(fs * duration), endpoint=False)

# 2. توليد أمر التحكم الأساسي PWM (نسبة تشغيل 60%)
base_duty = 60.0
duty_cycle = np.full_like(t, base_duty)

# 3. محاكاة الهجوم الخفي في الفترة من الثانية 6 إلى الثانية 9
# المهاجم يرسل بتات سرية عبر إزاحة طفيفة جداً (±0.8%) في Duty Cycle
secret_bits = [1, 0, 1, 1, 0, 0, 1, 0, 1, 1, 0, 1]
attack_start, attack_end = 6.0, 9.0
bit_duration = (attack_end - attack_start) / len(secret_bits)

for i, bit in enumerate(secret_bits):
    t_s = attack_start + i * bit_duration
    t_e = t_s + bit_duration
    mask = (t >= t_s) & (t < t_e)
    shift = 0.8 if bit == 1 else -0.8  # إزاحة غير ملحوظة تشغيلياً
    duty_cycle[mask] += shift

# 4. محاكاة الاستجابة الفيزيائية للمحرك (نموذج من الدرجة الأولى لقصور المحرك الذاتي)
# ثابت زمني tau = 0.05 ثانية ليعكس استجابة مروحة أو محرك صغير
tau = 0.05
b, a = signal.butter(1, 1 / (2 * np.pi * tau), fs=fs)
motor_speed_rpm = signal.lfilter(b, a, duty_cycle * 50.0)  # 60% -> 3000 RPM

# 5. محاكاة قراءة مستشعر الاهتزاز ADXL345 (محور Z)
rng = np.random.default_rng(42)
# اهتزاز ناتج عن سرعة الدوران + ضوضاء المستشعر الطبيعية
vibration_z = (motor_speed_rpm / 3000.0) * 1.0 + rng.normal(0, 0.03, size=t.shape)

# إضافة تغيّر حمل طبيعي (Load Step) في الفترة من الثانية 2.5 إلى 4.5 (دون تغيّر في PWM!)
load_mask = (t >= 2.5) & (t <= 4.5)
vibration_z[load_mask] += 0.06

# 6. حفظ النتائج وعرض الرسم البياني للتحقق
plt.style.use('dark_background')
fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(11, 6), sharex=True)

ax1.plot(t, duty_cycle, color='#38bdf8', linewidth=1.5)
ax1.set_ylabel('PWM Duty Cycle (%)')
ax1.set_title('Physical-Cyber Coupling: PWM Command vs. ADXL345 Vibration')
ax1.axvspan(6.0, 9.0, color='#ef4444', alpha=0.15, label='Covert PWM Channel (6s - 9s)')
ax1.legend(loc='upper left')
ax1.grid(alpha=0.2)

ax2.plot(t, vibration_z, color='#34d399', linewidth=0.9)
ax2.set_ylabel('ADXL345 Vib-Z (g)')
ax2.set_xlabel('Time (seconds)')
ax2.axvspan(2.5, 4.5, color='#f59e0b', alpha=0.15, label='Normal Load Step (2.5s - 4.5s)')
ax2.axvspan(6.0, 9.0, color='#ef4444', alpha=0.15, label='Covert Vibration Leakage')
ax2.legend(loc='upper left')
ax2.grid(alpha=0.2)

plt.tight_layout()
plt.savefig('step1_verification.png', dpi=150)
print("Step 1 completed successfully! Saved chart to step1_verification.png")
plt.show()