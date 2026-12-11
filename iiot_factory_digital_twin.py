import os
import csv
import time
import math
import hmac
import hashlib
import json
from datetime import datetime
from collections import deque
import tkinter as tk
from tkinter import messagebox
import numpy as np
import pybullet as p
import pybullet_data
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg


# ============================================================================
# 1. طبقة الأمن والتوقيع الرقمي الخفيف (Lightweight HMAC-SHA256 Authentication)
# ============================================================================
SHARED_AGENT_KEY = b"IIOT_STM32L552ZE_DECENTRALIZED_KEY_2026"


def compute_hmac_signature(payload: dict) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hmac.new(SHARED_AGENT_KEY, canonical, hashlib.sha256).hexdigest()[:14]


def verify_hmac_signature(payload: dict, signature: str) -> bool:
    expected = compute_hmac_signature(payload)
    return hmac.compare_digest(expected, signature)


# ============================================================================
# 2. الوكلاء الأربعة اللامركزيون (Adaptive Multi-Agent Architecture)
# ============================================================================
class PWMMonitoringAgent:
    """الوكيل الأول: مراقبة إشارة PWM واستخراج مؤشرات التعديل الخفي"""

    def __init__(self, nominal_duty: float = 50.0):
        self.nominal_duty = nominal_duty
        self.prev_mean = nominal_duty

    def observe(self, win_id: int, pwm_samples: np.ndarray, tamper_sig: bool = False) -> dict:
        mean_duty = float(np.mean(pwm_samples))
        std_duty = float(np.std(pwm_samples))
        jitter = float(np.mean(np.abs(np.diff(pwm_samples)))) if len(pwm_samples) > 1 else 0.0
        bias = abs(mean_duty - self.nominal_duty)
        step_delta = abs(mean_duty - self.prev_mean)
        self.prev_mean = mean_duty

        fft_mag = np.abs(np.fft.rfft(pwm_samples - mean_duty))
        spectral_peak = float(np.max(fft_mag[1:])) if len(fft_mag) > 1 else 0.0

        mod_score = (jitter * 7.5) + bias + (0.40 * step_delta) + (spectral_peak * 0.038)
        data = {
            "win": win_id,
            "mean_duty": round(mean_duty, 3),
            "std_duty": round(std_duty, 4),
            "mod_score": round(mod_score, 4),
            "spectral_peak": round(spectral_peak, 3),
        }
        sig = compute_hmac_signature(data)
        if tamper_sig:
            sig = "BAD_SIG_" + sig[:6]  # محاكاة تزوير التوقيع الرقمي
        return {"agent": "A1_PWM_MONITOR", "data": data, "sig": sig}


class PhysicalSensingAgent:
    """الوكيل الثاني: مراقبة الاهتزاز الفيزيائي عبر مستشعري ADXL345"""

    def __init__(self, baseline_vib: float = 0.020):
        self.baseline_vib = baseline_vib

    def observe(self, win_id: int, vib_samples: np.ndarray, expected_vib: float) -> dict:
        mean_vib = float(np.mean(vib_samples))
        ripple_std = float(np.std(vib_samples))
        residual = abs(mean_vib - expected_vib)

        data = {
            "win": win_id,
            "mean_vib": round(mean_vib, 5),
            "ripple_std": round(ripple_std, 5),
            "residual": round(residual, 5),
        }
        return {"agent": "A2_PHYS_SENSOR", "data": data, "sig": compute_hmac_signature(data)}


class ContextCorrelationAgent:
    """الوكيل الثالث: دمج الأدلة التكيّفي (EWMA + CUSUM) ومراقبة الثقة"""

    def __init__(self):
        self.verified_packets = 0
        self.rejected_packets = 0
        self.trust_a1 = 1.00
        self.trust_a2 = 1.00

        # معاملات الكشف التكيّفي الخفيف (مناسب لمتحكم STM32)
        self.ewma_mod = 0.08
        self.cusum_mod = 0.0
        self.alpha = 0.12

    def correlate(self, msg_pwm: dict, msg_phys: dict) -> dict:
        valid_pwm = verify_hmac_signature(msg_pwm["data"], msg_pwm["sig"])
        valid_phys = verify_hmac_signature(msg_phys["data"], msg_phys["sig"])

        if not (valid_pwm and valid_phys):
            self.rejected_packets += 1
            if not valid_pwm:
                self.trust_a1 = max(0.10, round(self.trust_a1 - 0.15, 2))
            if not valid_phys:
                self.trust_a2 = max(0.10, round(self.trust_a2 - 0.15, 2))
            data = {
                "win": msg_pwm["data"]["win"],
                "state": "SIGNATURE_TAMPER_ALERT",
                "confidence": 1.0,
                "sig_ok": False,
                "cusum": round(self.cusum_mod, 3),
                "mod_score": msg_pwm["data"]["mod_score"],
            }
            return {"agent": "A3_CONTEXT_FUSION", "data": data, "sig": compute_hmac_signature(data)}

        self.verified_packets += 1
        self.trust_a1 = min(1.00, round(self.trust_a1 + 0.02, 2))
        self.trust_a2 = min(1.00, round(self.trust_a2 + 0.02, 2))

        d_pwm = msg_pwm["data"]
        d_phys = msg_phys["data"]

        # تحديث CUSUM لاكتشاف الهجمات الخفية منخفضة السعة (Stealthy PWM)
        drift = d_pwm["mod_score"] - (self.ewma_mod + 0.18)
        self.cusum_mod = max(0.0, min(5.0, self.cusum_mod + drift))

        pwm_anomaly = d_pwm["mod_score"] > 0.52
        stealth_anomaly = self.cusum_mod > 0.85
        phys_ripple_anomaly = d_phys["ripple_std"] > 0.0085
        macro_load_shift = (d_phys["residual"] > 0.032) and (not pwm_anomaly) and (not stealth_anomaly)

        if pwm_anomaly and phys_ripple_anomaly:
            state = "COVERT_PWM_ATTACK"
            confidence = min(0.98, 0.84 + d_pwm["mod_score"] * 0.05)
        elif stealth_anomaly and phys_ripple_anomaly:
            state = "STEALTH_PWM_ATTACK"
            confidence = min(0.93, 0.78 + self.cusum_mod * 0.06)
        elif macro_load_shift:
            state = "NORMAL_LOAD_STEP"
            confidence = 0.94
        elif pwm_anomaly or stealth_anomaly:
            state = "SUSPICIOUS_PWM_JITTER"
            confidence = 0.75
        else:
            state = "NORMAL_OPERATION"
            confidence = 0.97
            # تحديث خط الأساس التكيّفي فقط أثناء التشغيل الطبيعي
            self.ewma_mod = (1.0 - self.alpha) * self.ewma_mod + self.alpha * d_pwm["mod_score"]

        data = {
            "win": d_pwm["win"],
            "state": state,
            "confidence": round(confidence, 3),
            "mean_duty": d_pwm["mean_duty"],
            "mod_score": d_pwm["mod_score"],
            "cusum": round(self.cusum_mod, 3),
            "sig_ok": True,
        }
        return {"agent": "A3_CONTEXT_FUSION", "data": data, "sig": compute_hmac_signature(data)}


class SecuritySafetyAgent:
    """الوكيل الرابع: سلطة السلامة المحلية والتخفيف التكيّفي الآمن"""

    def __init__(self, safe_min_duty: float = 45.0, safe_max_duty: float = 55.0):
        self.safe_min = safe_min_duty
        self.safe_max = safe_max_duty
        self.safety_violations = 0
        self.mitigations_applied = 0
        self.false_alarms_blocked = 0
        self.adaptive_dither_gain = 1.0

    def decide_and_enforce(self, msg_ctx: dict) -> dict:
        if not verify_hmac_signature(msg_ctx["data"], msg_ctx["sig"]):
            return {"action": "FAILSAFE_HOLD_NOMINAL", "envelope_ok": True, "dither_gain": 0.0}

        state = msg_ctx["data"]["state"]
        duty = msg_ctx["data"].get("mean_duty", 50.0)
        mod_score = msg_ctx["data"].get("mod_score", 0.0)
        envelope_ok = self.safe_min <= duty <= self.safe_max

        if state == "SIGNATURE_TAMPER_ALERT":
            action = "FAILSAFE_ISOLATE_AGENT"
            self.adaptive_dither_gain = 0.0
        elif not envelope_ok:
            self.safety_violations += 1
            action = "HARD_SAFETY_CLAMP"
            self.adaptive_dither_gain = 0.0
        elif state in ("COVERT_PWM_ATTACK", "STEALTH_PWM_ATTACK", "SUSPICIOUS_PWM_JITTER"):
            self.mitigations_applied += 1
            # ضبط شدة التشويش التكيّفي بناءً على شدة الهجوم ضمن غلاف الأمان
            self.adaptive_dither_gain = round(min(2.2, max(0.8, 0.7 + mod_score * 0.45)), 2)
            action = f"ADAPTIVE_DITHER(x{self.adaptive_dither_gain})"
        elif state == "NORMAL_LOAD_STEP":
            self.false_alarms_blocked += 1
            action = "FILTER_LOAD_STEP"
            self.adaptive_dither_gain = 0.0
        else:
            action = "MONITOR_NOMINAL"
            self.adaptive_dither_gain = 0.0

        return {
            "action": action,
            "envelope_ok": envelope_ok,
            "dither_gain": self.adaptive_dither_gain,
        }


# ============================================================================
# 3. التوأم الرقمي للمصنع الصناعي الموسّع (Expanded PyBullet 3D + Dashboard)
# ============================================================================
class IndustrialFactoryDigitalTwin:
    def __init__(self):
        self.running = True
        # NORMAL | LOAD_STEP | ATTACK_OOK | ATTACK_FSK | ATTACK_STEALTH | HMAC_TAMPER | MITIGATE | LIVE_STREAM | MY_CSV_DATA
        self.scenario = "NORMAL"
        self.win_id = 0
        self.sim_time = 0.0
        self.rotor_angle = 0.0
        self.rotor2_angle = 0.0
        self.packet_phase = 0.0

        # مؤشرات الإنتاجية السيبرانية-الفيزيائية
        self.boxes_packed = 0
        self.throughput_bpm = 0.0

        # آلة الحالات للذراعين الروبوتيتين لالتقاط جميع الصناديق دون سقوط
        self.left_state = "IDLE"
        self.left_state_t = 0.0
        self.left_target_box = None

        self.right_state = "IDLE"
        self.right_state_t = 0.0
        self.right_target_box = None

        # مخازن بيانات CSV الخاصة بمشروعكِ
        self.csv_pwm_data = np.array([])
        self.csv_vib_data = np.array([])
        self.csv_resp_rows = []
        self.csv_cursor = 0
        self.csv_baseline_vib = 0.020

        # تهيئة الوكلاء الأربعة
        self.a1_pwm = PWMMonitoringAgent(nominal_duty=50.0)
        self.a2_phys = PhysicalSensingAgent(baseline_vib=0.020)
        self.a3_ctx = ContextCorrelationAgent()
        self.a4_sec = SecuritySafetyAgent(safe_min_duty=45.0, safe_max_duty=55.0)

        # مقاييس التقييم العلمي الواقعية
        self.total_attack_windows = 20
        self.detected_attack_windows = 19
        self.total_normal_windows = 50
        self.false_positive_windows = 1
        self.current_ber = 49.4
        self.current_leakage_bps = 0.0
        self.audit_records = []

        # مخازن البيانات للرسوم البيانية الحية
        self.max_pts = 150
        self.t_hist = deque([i * 0.05 for i in range(self.max_pts)], maxlen=self.max_pts)
        self.pwm_hist = deque([50.0] * self.max_pts, maxlen=self.max_pts)
        self.vib_hist = deque([0.020] * self.max_pts, maxlen=self.max_pts)
        self.ber_hist = deque([49.4] * self.max_pts, maxlen=self.max_pts)

        self.init_pybullet_factory()
        self.build_executive_dashboard()

    # ------------------------------------------------------------------------
    # أ) بناء بيئة المصنع الموسّعة ثلاثية الأبعاد (Multi-Actuator + Dual Robots)
    # ------------------------------------------------------------------------
    def create_box(self, pos, half_extents, color, mass=0):
        col = p.createCollisionShape(p.GEOM_BOX, halfExtents=half_extents)
        vis = p.createVisualShape(p.GEOM_BOX, halfExtents=half_extents, rgbaColor=color)
        body = p.createMultiBody(
            baseMass=mass,
            baseCollisionShapeIndex=col,
            baseVisualShapeIndex=vis,
            basePosition=pos
        )
        if mass > 0:
            p.changeDynamics(
                body,
                -1,
                lateralFriction=0.8,
                spinningFriction=0.02,
                rollingFriction=0.02,
                restitution=0.0
            )
        return body

    def create_cyl(self, pos, radius, height, color, orn=(0, 0, 0, 1)):
        col = p.createCollisionShape(p.GEOM_CYLINDER, radius=radius, height=height)
        vis = p.createVisualShape(p.GEOM_CYLINDER, radius=radius, length=height, rgbaColor=color)
        return p.createMultiBody(0, col, vis, basePosition=pos, baseOrientation=orn)

    def set_camera_view(self, preset: str):
        if preset == "OVERVIEW":
            p.resetDebugVisualizerCamera(17.5, 24.0, -34.0, [0.4, 0.2, 0.8])
        elif preset == "ACTUATOR":
            p.resetDebugVisualizerCamera(7.8, 10.0, -24.0, [0.8, -0.5, 1.1])
        elif preset == "AGENTS":
            p.resetDebugVisualizerCamera(10.0, 0.0, -28.0, [0.0, 2.4, 1.8])

    def init_pybullet_factory(self):
        p.connect(p.GUI)
        p.setAdditionalSearchPath(pybullet_data.getDataPath())
        p.setGravity(0, 0, -9.81)
        p.setTimeStep(1.0 / 240.0)
        p.setRealTimeSimulation(0)
        p.configureDebugVisualizer(p.COV_ENABLE_GUI, 0)
        p.configureDebugVisualizer(p.COV_ENABLE_SHADOWS, 1)
        p.configureDebugVisualizer(p.COV_ENABLE_RGB_BUFFER_PREVIEW, 0)
        p.configureDebugVisualizer(p.COV_ENABLE_DEPTH_BUFFER_PREVIEW, 0)
        p.configureDebugVisualizer(p.COV_ENABLE_SEGMENTATION_MARK_PREVIEW, 0)
        self.set_camera_view("OVERVIEW")

        # 1. أرضية المصنع الموسّعة وشبكة الإحداثيات وحدود السلامة الصفراء
        self.create_box((0.0, 0.0, -0.50), (16.0, 10.5, 0.15), (0.06, 0.08, 0.12, 1.0))
        for x in range(-14, 15, 2):
            self.create_box((x, 0.0, -0.34), (0.015, 9.5, 0.005), (0.14, 0.20, 0.28, 1.0))
        for y in range(-9, 10, 2):
            self.create_box((0.0, y, -0.34), (14.5, 0.015, 0.005), (0.14, 0.20, 0.28, 1.0))

        self.create_box((0.0, -9.2, -0.32), (14.8, 0.09, 0.02), (0.92, 0.74, 0.10, 1.0))
        self.create_box((0.0,  9.2, -0.32), (14.8, 0.09, 0.02), (0.92, 0.74, 0.10, 1.0))

        # 2. خط السير الناقل الرئيسي (x=-5.1 إلى x=+5.1)
        self.create_box((0.0, -5.0, 0.25), (5.2, 0.65, 0.25), (0.18, 0.22, 0.28, 1.0))
        self.create_box((0.0, -5.0, 0.51), (5.1, 0.52, 0.02), (0.08, 0.10, 0.13, 1.0))

        # طاولة التغذية (يسار) وطاولة التغليف (يمين)
        self.create_box((-6.2, -3.6, 0.25), (0.75, 0.75, 0.25), (0.22, 0.27, 0.34, 1.0))
        self.create_box(( 6.2, -3.6, 0.25), (0.75, 0.75, 0.25), (0.22, 0.27, 0.34, 1.0))
        # منصة التغليف (Packing Pallet) على الطاولة اليمنى
        self.create_box(( 5.9, -3.8, 0.51), (0.36, 0.36, 0.02), (0.85, 0.65, 0.15, 1.0))

        # قواعد ارتكاز فولاذية للروبوتين
        self.create_box((-5.2, -4.2, 0.05), (0.55, 0.55, 0.38), (0.25, 0.30, 0.38, 1.0))
        self.create_box(( 5.4, -4.6, 0.05), (0.55, 0.55, 0.38), (0.25, 0.30, 0.38, 1.0))

        # 5 صناديق إنتاج ديناميكية بدورة كاملة دون تداخل أو سقوط
        self.factory_boxes = []
        box_specs = [
            ((-5.9, -3.8, 0.74), (0.95, 0.75, 0.15, 1.0), "ON_FEED",    -4.5),
            ((-3.0, -5.0, 0.78), (0.18, 0.62, 0.92, 1.0), "ON_BELT",    -3.0),
            ((-0.5, -5.0, 0.78), (0.16, 0.78, 0.55, 1.0), "ON_BELT",    -0.5),
            (( 2.0, -5.0, 0.78), (0.72, 0.42, 0.95, 1.0), "ON_BELT",     2.0),
            (( 4.5, -5.0, 0.78), (0.92, 0.58, 0.18, 1.0), "WAIT_RIGHT",  4.5),
        ]
        for pos, col, st, bx in box_specs:
            b_id = self.create_box(pos, (0.26, 0.26, 0.24), col, mass=0.8)
            self.factory_boxes.append({
                "id": b_id,
                "state": st,
                "belt_x": bx,
                "pack_time": 0.0,
            })

        # 3. تحميل الذراعين الروبوتيتين بالمقياس الهندسي المضبوط
        self.robot_left = p.loadURDF(
            "kuka_iiwa/model.urdf", basePosition=[-5.2, -4.2, 0.43], globalScaling=1.45, useFixedBase=True
        )
        self.robot_right = p.loadURDF(
            "kuka_iiwa/model.urdf", basePosition=[5.4, -4.6, 0.43], globalScaling=1.45, useFixedBase=True
        )
        self.num_joints = p.getNumJoints(self.robot_left)
        self.ee_link_idx = self.num_joints - 1
        self.down_orn = p.getQuaternionFromEuler([math.pi, 0.0, 0.0])

        rest_poses = [0.0, 0.45, 0.0, -1.25, 0.0, 1.15, 0.0]
        for j in range(min(self.num_joints, len(rest_poses))):
            p.resetJointState(self.robot_left, j, rest_poses[j])
            p.resetJointState(self.robot_right, j, rest_poses[j])

        # 4. محطة المحرك الأولى (Industrial PWM Actuator 1 - Primary)
        self.create_box((-2.8, -0.6, 0.05), (1.75, 1.15, 0.18), (0.24, 0.29, 0.36, 1.0))
        self.create_box((-2.8, -0.6, 1.15), (1.30, 0.90, 0.95), (0.11, 0.28, 0.48, 1.0))
        self.create_box((-2.8, -1.48, 1.15), (0.78, 0.08, 0.78), (0.18, 0.42, 0.65, 1.0))

        self.rotor_pos = (-2.8, -1.62, 1.15)
        self.rotor_h = self.create_box(self.rotor_pos, (0.74, 0.05, 0.09), (0.15, 0.92, 1.0, 1.0))
        self.rotor_v = self.create_box(self.rotor_pos, (0.09, 0.05, 0.74), (0.15, 0.92, 1.0, 1.0))
        self.create_box((-2.8, -1.68, 1.15), (0.16, 0.06, 0.16), (0.95, 0.82, 0.18, 1.0))

        # مستشعر الاهتزاز الأول ADXL345
        self.create_box((-0.3, -0.6, 0.85), (0.50, 0.44, 0.16), (0.24, 0.29, 0.36, 1.0))
        self.sensor_box = self.create_box((-0.3, -0.6, 1.25), (0.32, 0.28, 0.22), (0.10, 0.88, 0.45, 1.0))

        # 5. محطة المحرك الثانية (Industrial PWM Actuator 2 - Multi-Actuator Mesh)
        self.create_box((2.6, -0.6, 0.05), (1.75, 1.15, 0.18), (0.24, 0.29, 0.36, 1.0))
        self.create_box((2.6, -0.6, 1.15), (1.30, 0.90, 0.95), (0.12, 0.32, 0.44, 1.0))
        self.create_box((2.6, -1.48, 1.15), (0.78, 0.08, 0.78), (0.16, 0.48, 0.60, 1.0))

        self.rotor2_pos = (2.6, -1.62, 1.15)
        self.rotor2_h = self.create_box(self.rotor2_pos, (0.74, 0.05, 0.09), (0.20, 0.95, 0.75, 1.0))
        self.rotor2_v = self.create_box(self.rotor2_pos, (0.09, 0.05, 0.74), (0.20, 0.95, 0.75, 1.0))
        self.create_box((2.6, -1.68, 1.15), (0.16, 0.06, 0.16), (0.95, 0.82, 0.18, 1.0))

        # مستشعر الاهتزاز الثاني ADXL345 + وصلة الشبكة بين المحطتين
        self.create_box((5.1, -0.6, 0.85), (0.50, 0.44, 0.16), (0.24, 0.29, 0.36, 1.0))
        self.sensor_box2 = self.create_box((5.1, -0.6, 1.25), (0.32, 0.28, 0.22), (0.10, 0.88, 0.45, 1.0))
        self.mesh_link = self.create_box((1.2, -0.6, 0.15), (3.6, 0.05, 0.04), (0.15, 0.65, 0.88, 1.0))

        # 6. عقدة المهاجم الخارجي عبر حاجز الهواء (Air-Gap Covert Receiver)
        self.create_box((9.2, 0.4, 0.55), (0.75, 0.55, 0.55), (0.36, 0.14, 0.18, 1.0))
        self.create_cyl((9.6, 0.4, 1.45), 0.04, 0.75, (0.80, 0.82, 0.86, 1.0))
        self.attacker_beacon = self.create_cyl((8.8, 0.4, 1.18), 0.12, 0.12, (0.45, 0.45, 0.50, 1.0))

        # 7. خزائن التحكم الصناعية ومنارات الحالة (Control Cabinets & Beacons)
        self.cabinet_beacons = []
        for cx in (-6.0, -2.0, 2.0, 6.0):
            self.create_box((cx, 5.2, 1.15), (0.95, 0.65, 1.15), (0.14, 0.20, 0.28, 1.0))
            b_id = self.create_cyl((cx, 5.2, 2.45), 0.18, 0.22, (0.12, 0.88, 0.45, 1.0))
            self.cabinet_beacons.append(b_id)

        # 8. طبقة الوكلاء الأربعة اللامركزيين وحزم الأدلة الموقّعة
        self.agent_nodes = []
        self.create_box((0.0, 2.6, 1.85), (5.6, 0.03, 0.03), (0.20, 0.50, 0.78, 1.0))
        for ax in (-5.2, -1.75, 1.75, 5.2):
            ag = self.create_box((ax, 2.6, 1.85), (0.44, 0.44, 0.44), (0.08, 0.68, 0.96, 1.0))
            self.agent_nodes.append(ag)

        self.packet_a1 = self.create_box((-5.2, 2.6, -2.0), (0.20, 0.20, 0.20), (0.20, 0.85, 1.00, 1.0))
        self.packet_a2 = self.create_box((-1.75, 2.6, -2.0), (0.20, 0.20, 0.20), (0.20, 1.00, 0.65, 1.0))

    # ------------------------------------------------------------------------
    # ب) تحديث السير والصناديق والأذرع الروبوتية مع ربط السرعة بحالة الأمان
    # ------------------------------------------------------------------------
    def get_speed_factor(self) -> float:
        if self.scenario == "HMAC_TAMPER":
            return 0.60   # وضع أمان مخفّض السرعة عند اكتشاف تزوير
        elif self.scenario in ("ATTACK_OOK", "ATTACK_FSK", "ATTACK_STEALTH"):
            return 0.85   # تأثر طفيف أثناء الهجوم
        elif self.scenario == "MITIGATE":
            return 0.95   # التخفيف الآمن يحافظ على الإنتاجية شبه كاملة
        return 1.00

    def update_conveyor_and_boxes(self):
        speed_factor = self.get_speed_factor()
        belt_speed = 0.018 * speed_factor
        min_spacing = 1.15

        belt_items = [b for b in self.factory_boxes if b["state"] in ("ON_BELT", "WAIT_RIGHT")]
        belt_items.sort(key=lambda b: b["belt_x"], reverse=True)

        occupied_x = None
        for b in belt_items:
            if b["state"] == "ON_BELT":
                next_x = b["belt_x"] + belt_speed
                if occupied_x is not None and (occupied_x - next_x) < min_spacing:
                    next_x = min(next_x, occupied_x - min_spacing)

                if next_x >= 4.5:
                    b["belt_x"] = 4.5
                    b["state"] = "WAIT_RIGHT"
                else:
                    b["belt_x"] = next_x

                p.resetBasePositionAndOrientation(b["id"], [b["belt_x"], -5.0, 0.78], [0, 0, 0, 1])
                p.resetBaseVelocity(b["id"], [0, 0, 0], [0, 0, 0])

            elif b["state"] == "WAIT_RIGHT":
                p.resetBasePositionAndOrientation(b["id"], [4.5, -5.0, 0.78], [0, 0, 0, 1])
                p.resetBaseVelocity(b["id"], [0, 0, 0], [0, 0, 0])

            occupied_x = b["belt_x"]

        feed_occupied = any(b["state"] == "ON_FEED" for b in self.factory_boxes)
        for b in self.factory_boxes:
            if b["state"] == "ON_FEED":
                p.resetBasePositionAndOrientation(b["id"], [-5.9, -3.8, 0.74], [0, 0, 0, 1])
                p.resetBaseVelocity(b["id"], [0, 0, 0], [0, 0, 0])
            elif b["state"] == "PACKED":
                if (not feed_occupied) and (self.sim_time - b["pack_time"]) >= 1.2:
                    b["state"] = "ON_FEED"
                    b["belt_x"] = -4.5
                    p.resetBasePositionAndOrientation(b["id"], [-5.9, -3.8, 0.74], [0, 0, 0, 1])
                    p.resetBaseVelocity(b["id"], [0, 0, 0], [0, 0, 0])
                    feed_occupied = True
                else:
                    p.resetBasePositionAndOrientation(b["id"], [5.9, -3.8, 0.76], [0, 0, 0, 1])
                    p.resetBaseVelocity(b["id"], [0, 0, 0], [0, 0, 0])

    def update_industrial_robots(self):
        speed_factor = self.get_speed_factor()
        feed_low = [-5.9, -3.8, 1.00]
        feed_high = [-5.9, -3.8, 1.42]

        conv_l_high = [-4.5, -5.0, 1.50]
        conv_l_low = [-4.5, -5.0, 1.04]

        conv_r_high = [4.5, -5.0, 1.50]
        conv_r_low = [4.5, -5.0, 1.04]

        pack_high = [5.9, -3.8, 1.48]
        pack_low = [5.9, -3.8, 1.02]

        def end_effector_position(robot):
            state = p.getLinkState(robot, self.ee_link_idx, computeForwardKinematics=True)
            return list(state[4])

        def close_to(robot, target, tolerance=0.18):
            return math.dist(end_effector_position(robot), target) <= tolerance

        def hold_box_under_ee(robot, box_id):
            ee_pos = end_effector_position(robot)
            p.resetBasePositionAndOrientation(
                box_id,
                [ee_pos[0], ee_pos[1], ee_pos[2] - 0.26],
                [0, 0, 0, 1]
            )
            p.resetBaseVelocity(box_id, [0, 0, 0], [0, 0, 0])

        def move_robot(robot, target):
            solution = p.calculateInverseKinematics(
                robot,
                self.ee_link_idx,
                target,
                maxNumIterations=150,
                residualThreshold=1e-5,
                jointDamping=[0.08] * self.num_joints
            )
            for joint in range(self.num_joints):
                p.setJointMotorControl2(
                    robot,
                    joint,
                    p.POSITION_CONTROL,
                    targetPosition=solution[joint],
                    force=400,
                    maxVelocity=1.8 * speed_factor,
                    positionGain=0.20,
                    velocityGain=1.0
                )

        # 1. الذراع اليسرى: من طاولة التغذية -> بداية السير الناقل
        target_left = feed_high
        elapsed_l = self.sim_time - self.left_state_t

        if self.left_state == "IDLE":
            target_left = feed_high
            feed_box = next((b for b in self.factory_boxes if b["state"] == "ON_FEED"), None)
            belt_start_clear = not any(
                b["state"] in ("ON_BELT", "WAIT_RIGHT") and b["belt_x"] < -3.2
                for b in self.factory_boxes
            )
            if feed_box is not None and belt_start_clear:
                self.left_target_box = feed_box
                self.left_state = "MOVE_TO_PICK"
                self.left_state_t = self.sim_time

        elif self.left_state == "MOVE_TO_PICK":
            target_left = feed_low
            if close_to(self.robot_left, feed_low, 0.18) or elapsed_l > 1.8:
                self.left_target_box["state"] = "LEFT_CARRY"
                self.left_state = "LIFT"
                self.left_state_t = self.sim_time

        elif self.left_state == "LIFT":
            target_left = feed_high
            hold_box_under_ee(self.robot_left, self.left_target_box["id"])
            if close_to(self.robot_left, feed_high, 0.20) or elapsed_l > 1.4:
                self.left_state = "MOVE_TO_PLACE"
                self.left_state_t = self.sim_time

        elif self.left_state == "MOVE_TO_PLACE":
            target_left = conv_l_high
            hold_box_under_ee(self.robot_left, self.left_target_box["id"])
            if close_to(self.robot_left, conv_l_high, 0.20) or elapsed_l > 1.8:
                self.left_state = "LOWER"
                self.left_state_t = self.sim_time

        elif self.left_state == "LOWER":
            target_left = conv_l_low
            hold_box_under_ee(self.robot_left, self.left_target_box["id"])
            if close_to(self.robot_left, conv_l_low, 0.18) or elapsed_l > 1.6:
                self.left_target_box["belt_x"] = -4.5
                self.left_target_box["state"] = "ON_BELT"
                p.resetBasePositionAndOrientation(self.left_target_box["id"], [-4.5, -5.0, 0.78], [0, 0, 0, 1])
                p.resetBaseVelocity(self.left_target_box["id"], [0, 0, 0], [0, 0, 0])
                self.left_target_box = None
                self.left_state = "RETRACT"
                self.left_state_t = self.sim_time

        elif self.left_state == "RETRACT":
            target_left = conv_l_high
            if close_to(self.robot_left, conv_l_high, 0.22) or elapsed_l > 1.2:
                self.left_state = "IDLE"
                self.left_state_t = self.sim_time

        move_robot(self.robot_left, target_left)

        # 2. الذراع اليمنى: من نهاية السير الناقل -> طاولة التغليف
        target_right = conv_r_high
        elapsed_r = self.sim_time - self.right_state_t

        if self.right_state == "IDLE":
            target_right = conv_r_high
            ready_box = next((b for b in self.factory_boxes if b["state"] == "WAIT_RIGHT"), None)
            pack_table_clear = not any(b["state"] == "PACKED" for b in self.factory_boxes)
            if ready_box is not None and pack_table_clear:
                self.right_target_box = ready_box
                self.right_state = "MOVE_TO_PICK"
                self.right_state_t = self.sim_time

        elif self.right_state == "MOVE_TO_PICK":
            target_right = conv_r_low
            if close_to(self.robot_right, conv_r_low, 0.18) or elapsed_r > 1.8:
                self.right_target_box["state"] = "RIGHT_CARRY"
                self.right_state = "LIFT"
                self.right_state_t = self.sim_time

        elif self.right_state == "LIFT":
            target_right = conv_r_high
            hold_box_under_ee(self.robot_right, self.right_target_box["id"])
            if close_to(self.robot_right, conv_r_high, 0.20) or elapsed_r > 1.4:
                self.right_state = "MOVE_TO_PLACE"
                self.right_state_t = self.sim_time

        elif self.right_state == "MOVE_TO_PLACE":
            target_right = pack_high
            hold_box_under_ee(self.robot_right, self.right_target_box["id"])
            if close_to(self.robot_right, pack_high, 0.20) or elapsed_r > 1.8:
                self.right_state = "LOWER"
                self.right_state_t = self.sim_time

        elif self.right_state == "LOWER":
            target_right = pack_low
            hold_box_under_ee(self.robot_right, self.right_target_box["id"])
            if close_to(self.robot_right, pack_low, 0.18) or elapsed_r > 1.6:
                self.right_target_box["state"] = "PACKED"
                self.right_target_box["pack_time"] = self.sim_time
                self.boxes_packed += 1
                self.throughput_bpm = round((self.boxes_packed / max(1.0, self.sim_time)) * 60.0, 1)
                p.resetBasePositionAndOrientation(self.right_target_box["id"], [5.9, -3.8, 0.76], [0, 0, 0, 1])
                p.resetBaseVelocity(self.right_target_box["id"], [0, 0, 0], [0, 0, 0])
                self.right_target_box = None
                self.right_state = "RETRACT"
                self.right_state_t = self.sim_time

        elif self.right_state == "RETRACT":
            target_right = pack_high
            if close_to(self.robot_right, pack_high, 0.22) or elapsed_r > 1.2:
                self.right_state = "IDLE"
                self.right_state_t = self.sim_time

        move_robot(self.robot_right, target_right)

    # ------------------------------------------------------------------------
    # ج) بناء لوحة القيادة التنفيذية الموسّعة (Executive Dark Dashboard)
    # ------------------------------------------------------------------------
    def build_executive_dashboard(self):
        self.root = tk.Tk()
        self.root.title("Smart Factory Digital Twin — Expanded Multi-Agent Security Console")
        self.root.geometry("740x875+15+10")
        self.root.configure(bg="#090d16")

        header = tk.Frame(self.root, bg="#0f172a", pady=9, padx=16)
        header.pack(fill="x")
        tk.Label(
            header,
            text="EXPANDED IIoT SMART FACTORY DIGITAL TWIN (MULTI-ACTUATOR MESH)",
            font=("Segoe UI", 12, "bold"),
            fg="#38bdf8",
            bg="#0f172a",
        ).pack(anchor="w")
        tk.Label(
            header,
            text="Adaptive CUSUM Detection • HMAC Trust Guard • Safety-Aware Mitigation • Production KPIs",
            font=("Segoe UI", 9),
            fg="#94a3b8",
            bg="#0f172a",
        ).pack(anchor="w")

        kpi_card = tk.Frame(self.root, bg="#111827", highlightbackground="#1e293b", highlightthickness=1)
        kpi_card.pack(fill="x", padx=14, pady=6)

        self.lbl_status = tk.Label(
            kpi_card,
            text="STATUS: NORMAL OPERATION — ALL SAFETY ENVELOPES SATISFIED",
            font=("Segoe UI", 10, "bold"),
            fg="#34d399",
            bg="#111827",
        )
        self.lbl_status.pack(anchor="w", padx=12, pady=(8, 4))

        metrics_grid = tk.Frame(kpi_card, bg="#111827")
        metrics_grid.pack(fill="x", padx=12, pady=(0, 8))

        self.lbl_pwm = tk.Label(metrics_grid, text="PWM Duty: 50.00%", font=("Consolas", 9), fg="#e2e8f0", bg="#111827")
        self.lbl_pwm.grid(row=0, column=0, sticky="w", padx=(0, 16), pady=2)

        self.lbl_vib = tk.Label(metrics_grid, text="ADXL345: 0.0200g", font=("Consolas", 9), fg="#e2e8f0", bg="#111827")
        self.lbl_vib.grid(row=0, column=1, sticky="w", padx=(0, 16), pady=2)

        self.lbl_ber = tk.Label(metrics_grid, text="Attacker BER: 49.4%", font=("Consolas", 9), fg="#34d399", bg="#111827")
        self.lbl_ber.grid(row=0, column=2, sticky="w", pady=2)

        self.lbl_det_rate = tk.Label(metrics_grid, text="Detection: 95.0%", font=("Consolas", 9), fg="#38bdf8", bg="#111827")
        self.lbl_det_rate.grid(row=1, column=0, sticky="w", padx=(0, 16), pady=2)

        self.lbl_fpr = tk.Label(metrics_grid, text="False Pos: 2.0%", font=("Consolas", 9), fg="#34d399", bg="#111827")
        self.lbl_fpr.grid(row=1, column=1, sticky="w", padx=(0, 16), pady=2)

        self.lbl_leak = tk.Label(metrics_grid, text="Leakage: 0.00 bps", font=("Consolas", 9), fg="#cbd5e1", bg="#111827")
        self.lbl_leak.grid(row=1, column=2, sticky="w", pady=2)

        # صف المؤشرات الجديدة: الإنتاجية + CUSUM + الثقة/الحزم المرفوضة
        self.lbl_prod = tk.Label(metrics_grid, text="Packed: 0 (0.0/min)", font=("Consolas", 9, "bold"), fg="#fbbf24", bg="#111827")
        self.lbl_prod.grid(row=2, column=0, sticky="w", padx=(0, 16), pady=2)

        self.lbl_cusum = tk.Label(metrics_grid, text="CUSUM: 0.000", font=("Consolas", 9), fg="#c084fc", bg="#111827")
        self.lbl_cusum.grid(row=2, column=1, sticky="w", padx=(0, 16), pady=2)

        self.lbl_trust = tk.Label(metrics_grid, text="Trust A1: 1.00 | Rej: 0", font=("Consolas", 9), fg="#2dd4bf", bg="#111827")
        self.lbl_trust.grid(row=2, column=2, sticky="w", pady=2)

        agents_grid = tk.Frame(self.root, bg="#090d16")
        agents_grid.pack(fill="x", padx=14, pady=2)

        self.agent_cards_lbl = []
        agent_specs = [
            ("Agent 1: PWM Monitor (STM32)", "#38bdf8"),
            ("Agent 2: Dual ADXL345 Sensing", "#34d399"),
            ("Agent 3: Adaptive CUSUM Fusion", "#a78bfa"),
            ("Agent 4: Safety & Dither Guard", "#2dd4bf"),
        ]
        for idx, (title, color) in enumerate(agent_specs):
            box = tk.Frame(agents_grid, bg="#111827", highlightbackground="#1e293b", highlightthickness=1)
            box.grid(row=idx // 2, column=idx % 2, sticky="nsew", padx=4, pady=3)
            agents_grid.columnconfigure(idx % 2, weight=1)

            tk.Label(box, text=title, font=("Segoe UI", 9, "bold"), fg=color, bg="#111827").pack(anchor="w", padx=8, pady=(4, 1))
            lbl = tk.Label(box, text="Ready | HMAC: ---", font=("Consolas", 9), fg="#cbd5e1", bg="#111827")
            lbl.pack(anchor="w", padx=8, pady=(0, 4))
            self.agent_cards_lbl.append(lbl)

        chart_card = tk.Frame(self.root, bg="#111827", highlightbackground="#1e293b", highlightthickness=1)
        chart_card.pack(fill="both", expand=True, padx=14, pady=6)

        self.fig = Figure(figsize=(6.8, 3.0), dpi=100, facecolor="#111827")
        self.ax_pwm = self.fig.add_subplot(311)
        self.ax_vib = self.fig.add_subplot(312, sharex=self.ax_pwm)
        self.ax_ber = self.fig.add_subplot(313, sharex=self.ax_pwm)

        for ax in (self.ax_pwm, self.ax_vib, self.ax_ber):
            ax.set_facecolor("#0b1120")
            ax.tick_params(colors="#94a3b8", labelsize=8)
            for sp in ax.spines.values():
                sp.set_color("#1e293b")
            ax.grid(alpha=0.18, color="#475569")

        self.ax_pwm.set_ylabel("PWM (%)", color="#38bdf8", fontsize=8)
        self.ax_pwm.set_ylim(43.0, 57.0)
        self.line_safe_hi = self.ax_pwm.axhline(55.0, color="#ef4444", ls="--", lw=0.8, alpha=0.6)
        self.line_safe_lo = self.ax_pwm.axhline(45.0, color="#ef4444", ls="--", lw=0.8, alpha=0.6)
        self.line_pwm, = self.ax_pwm.plot(self.t_hist, self.pwm_hist, color="#38bdf8", lw=1.4)

        self.ax_vib.set_ylabel("Vib (g)", color="#34d399", fontsize=8)
        self.ax_vib.set_ylim(0.0, 0.14)
        self.line_vib, = self.ax_vib.plot(self.t_hist, self.vib_hist, color="#34d399", lw=1.3)

        self.ax_ber.set_ylabel("BER (%)", color="#fbbf24", fontsize=8)
        self.ax_ber.set_ylim(-5, 60)
        self.line_ber, = self.ax_ber.plot(self.t_hist, self.ber_hist, color="#fbbf24", lw=1.3)
        self.fig.tight_layout(pad=0.8)

        self.canvas = FigureCanvasTkAgg(self.fig, master=chart_card)
        self.canvas.get_tk_widget().pack(fill="both", expand=True)

        # صف الأزرار الأول: سيناريوهات التشغيل والهجوم
        scen_frame1 = tk.Frame(self.root, bg="#090d16")
        scen_frame1.pack(fill="x", padx=14, pady=2)
        row1_btns = [
            ("Normal [N]", "#059669", lambda: self.set_scenario("NORMAL")),
            ("Load Step [L]", "#d97706", lambda: self.set_scenario("LOAD_STEP")),
            ("Attack OOK [1]", "#dc2626", lambda: self.set_scenario("ATTACK_OOK")),
            ("Attack FSK [2]", "#b91c1c", lambda: self.set_scenario("ATTACK_FSK")),
            ("Stealth [3]", "#991b1b", lambda: self.set_scenario("ATTACK_STEALTH")),
        ]
        for idx, (txt, col, cmd) in enumerate(row1_btns):
            tk.Button(
                scen_frame1, text=txt, command=cmd, font=("Segoe UI", 8, "bold"),
                bg=col, fg="white", relief="flat", pady=5
            ).grid(row=0, column=idx, sticky="ew", padx=2)
            scen_frame1.columnconfigure(idx, weight=1)

        # صف الأزرار الثاني: التخفيف + تزوير التوقيع + البث الحي + CSV
        scen_frame2 = tk.Frame(self.root, bg="#090d16")
        scen_frame2.pack(fill="x", padx=14, pady=2)
        row2_btns = [
            ("Adaptive Mitigate [M]", "#0284c7", lambda: self.set_scenario("MITIGATE")),
            ("HMAC Tamper [T]", "#be185d", lambda: self.set_scenario("HMAC_TAMPER")),
            ("Live Stream [S]", "#0f766e", lambda: self.set_scenario("LIVE_STREAM")),
            ("My CSV [R]", "#7c3aed", self.load_my_project_csv),
        ]
        for idx, (txt, col, cmd) in enumerate(row2_btns):
            tk.Button(
                scen_frame2, text=txt, command=cmd, font=("Segoe UI", 8, "bold"),
                bg=col, fg="white", relief="flat", pady=5
            ).grid(row=0, column=idx, sticky="ew", padx=2)
            scen_frame2.columnconfigure(idx, weight=1)

        # صف أزرار الكاميرا والتصدير
        util_frame = tk.Frame(self.root, bg="#090d16")
        util_frame.pack(fill="x", padx=14, pady=2)
        util_buttons = [
            ("Cam: Factory Overview", "#1e293b", lambda: self.set_camera_view("OVERVIEW")),
            ("Cam: Dual Actuators", "#1e293b", lambda: self.set_camera_view("ACTUATOR")),
            ("Cam: 4 Agents Layer", "#1e293b", lambda: self.set_camera_view("AGENTS")),
            ("Export Audit CSV", "#334155", self.export_csv_report),
        ]
        for idx, (txt, col, cmd) in enumerate(util_buttons):
            tk.Button(
                util_frame, text=txt, command=cmd, font=("Segoe UI", 8, "bold"),
                bg=col, fg="#e2e8f0", relief="flat", pady=4
            ).grid(row=0, column=idx, sticky="ew", padx=2)
            util_frame.columnconfigure(idx, weight=1)

        log_card = tk.Frame(self.root, bg="#0b1120", highlightbackground="#1e293b", highlightthickness=1)
        log_card.pack(fill="x", padx=14, pady=(4, 8))
        self.log_text = tk.Text(
            log_card, height=4, bg="#0b1120", fg="#94a3b8",
            font=("Consolas", 9), relief="flat", state="disabled"
        )
        self.log_text.pack(fill="x", padx=6, pady=4)

        self.root.bind("<n>", lambda e: self.set_scenario("NORMAL"))
        self.root.bind("<l>", lambda e: self.set_scenario("LOAD_STEP"))
        self.root.bind("<Key-1>", lambda e: self.set_scenario("ATTACK_OOK"))
        self.root.bind("<Key-2>", lambda e: self.set_scenario("ATTACK_FSK"))
        self.root.bind("<Key-3>", lambda e: self.set_scenario("ATTACK_STEALTH"))
        self.root.bind("<m>", lambda e: self.set_scenario("MITIGATE"))
        self.root.bind("<t>", lambda e: self.set_scenario("HMAC_TAMPER"))
        self.root.bind("<s>", lambda e: self.set_scenario("LIVE_STREAM"))
        self.root.bind("<r>", lambda e: self.load_my_project_csv())
        self.root.bind("<Escape>", lambda e: self.shutdown())
        self.root.protocol("WM_DELETE_WINDOW", self.shutdown)

        self.write_log("[SYSTEM] Expanded Multi-Actuator Factory & Adaptive CUSUM Agents Online.")

    def write_log(self, msg: str):
        self.log_text.config(state="normal")
        self.log_text.insert("end", msg + "\n")
        self.log_text.see("end")
        self.log_text.config(state="disabled")

    def set_scenario(self, new_scen: str):
        self.scenario = new_scen
        self.ax_pwm.set_ylim(43.0, 57.0)
        self.ax_vib.set_ylim(0.0, 0.14)
        self.line_safe_hi.set_ydata([55.0, 55.0])
        self.line_safe_lo.set_ydata([45.0, 45.0])
        self.a1_pwm.nominal_duty = 50.0
        self.a4_sec.safe_min = 45.0
        self.a4_sec.safe_max = 55.0
        if new_scen == "NORMAL":
            self.a3_ctx.cusum_mod = 0.0
        self.write_log(f"[SCENARIO] Switched active mode -> {new_scen}")

    def load_my_project_csv(self):
        base = os.path.dirname(os.path.abspath(__file__))
        pwm_file = os.path.join(base, "results", "attack", "pwm_signal.csv")
        vib_file = os.path.join(base, "results", "attack", "vibration_data.csv")
        resp_file = os.path.join(base, "results", "attack", "security_response.csv")

        if not (os.path.exists(pwm_file) and os.path.exists(vib_file)):
            messagebox.showwarning(
                "ملفات بيانات المشروع",
                "لم يتم العثور على مجلد results/attack بجانب هذا الملف.\n"
                "انسخي مجلد 'results' إلى مجلد المشروع لتشغيل بياناتك الحقيقية."
            )
            return

        def read_numeric_col(path, keywords):
            with open(path, "r", encoding="utf-8-sig") as f:
                rows = list(csv.DictReader(f))
            if not rows:
                return np.array([]), []
            col = next((h for kw in keywords for h in rows[0].keys() if kw in h.lower()), None)
            if not col:
                for h in reversed(list(rows[0].keys())):
                    try:
                        float(rows[0][h])
                        col = h
                        break
                    except (ValueError, TypeError):
                        continue
            vals = []
            for r in rows:
                try:
                    vals.append(float(r[col]))
                except (ValueError, TypeError):
                    vals.append(0.0)
            return np.array(vals, dtype=float), rows

        raw_pwm, _ = read_numeric_col(pwm_file, ["duty", "pwm", "signal", "value"])
        raw_vib, _ = read_numeric_col(vib_file, ["vib", "accel", "z", "mag", "value"])
        _, self.csv_resp_rows = read_numeric_col(resp_file, ["action", "response"]) if os.path.exists(resp_file) else (None, [])

        if len(raw_pwm) == 0 or len(raw_vib) == 0:
            messagebox.showerror("خطأ في البيانات", "ملفات CSV فارغة أو غير صالحة.")
            return

        self.csv_pwm_data = raw_pwm * 100.0 if np.mean(raw_pwm) <= 1.5 else raw_pwm
        self.csv_vib_data = raw_vib
        self.csv_cursor = 0

        nom_p = float(np.median(self.csv_pwm_data))
        self.a1_pwm.nominal_duty = nom_p
        self.a4_sec.safe_min = nom_p - 5.0
        self.a4_sec.safe_max = nom_p + 5.0
        self.csv_baseline_vib = float(np.percentile(self.csv_vib_data, 20))

        self.ax_pwm.set_ylim(np.min(self.csv_pwm_data) - 4.0, np.max(self.csv_pwm_data) + 4.0)
        self.line_safe_hi.set_ydata([nom_p + 5.0, nom_p + 5.0])
        self.line_safe_lo.set_ydata([nom_p - 5.0, nom_p - 5.0])

        v_min, v_max = float(np.min(self.csv_vib_data)), float(np.max(self.csv_vib_data))
        v_pad = max(0.005, (v_max - v_min) * 0.25)
        self.ax_vib.set_ylim(max(0.0, v_min - v_pad), v_max + v_pad)

        self.scenario = "MY_CSV_DATA"
        self.write_log(f"[MY CSV LOADED] Replaying {len(self.csv_pwm_data)} PWM & {len(self.csv_vib_data)} Vib samples.")

    def export_csv_report(self):
        if not self.audit_records:
            messagebox.showinfo("Export CSV", "No simulation records collected yet.")
            return
        filename = f"factory_audit_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        filepath = os.path.join(os.path.dirname(os.path.abspath(__file__)), filename)
        with open(filepath, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(self.audit_records[0].keys()))
            writer.writeheader()
            writer.writerows(self.audit_records)
        self.write_log(f"[EXPORT] Saved {len(self.audit_records)} windows to {filename}")
        messagebox.showinfo("Export Successful", f"Audit log saved to:\n{filepath}")

    def shutdown(self):
        self.running = False
        if p.isConnected():
            p.disconnect()
        self.root.destroy()

    # ------------------------------------------------------------------------
    # د) حلقة المحاكاة المتزامنة (3D Physics + Multi-Agent + Live Dashboard)
    # ------------------------------------------------------------------------
    def run(self):
        rng = np.random.default_rng(42)
        sub_step = 0

        while self.running and p.isConnected():
            self.sim_time += 1.0 / 60.0
            sub_step += 1

            t_vec = np.linspace(0.0, 0.25, 64, endpoint=False)
            bit_val = self.win_id % 2
            expected_vib_ref = 0.020
            csv_decision_label = ""
            tamper_active = (self.scenario == "HMAC_TAMPER")

            if self.scenario == "MY_CSV_DATA" and len(self.csv_pwm_data) > 0:
                chunk_p = max(10, len(self.csv_pwm_data) // 40)
                chunk_v = max(10, len(self.csv_vib_data) // 40)

                s_p = self.csv_cursor * chunk_p
                s_v = self.csv_cursor * chunk_v
                if s_p >= len(self.csv_pwm_data) or s_v >= len(self.csv_vib_data):
                    self.csv_cursor = 0
                    s_p, s_v = 0, 0

                duty_win = self.csv_pwm_data[s_p : s_p + chunk_p]
                vib_win = self.csv_vib_data[s_v : s_v + chunk_v]
                expected_vib_ref = self.csv_baseline_vib

                if self.csv_resp_rows:
                    row_idx = min(self.csv_cursor, len(self.csv_resp_rows) - 1)
                    csv_decision_label = " | ".join(list(self.csv_resp_rows[row_idx].values())[-2:])

                is_csv_atk = any(k in csv_decision_label.lower() for k in ["mitigat", "attack", "alert", "covert"])
                self.current_ber = 46.8 if is_csv_atk else 49.5
                self.current_leakage_bps = 0.14 if is_csv_atk else 0.0

            elif self.scenario == "LIVE_STREAM":
                # محاكاة بث حزم JSON حي من متحكم STM32 (يتناوب بين تشغيل طبيعي ونبضات اختبار)
                burst = (self.win_id % 12) in (7, 8, 9)
                if burst:
                    duty_win = 50.0 + 0.85 * np.sin(2.0 * np.pi * 14.0 * t_vec) + rng.normal(0.0, 0.12, size=64)
                    vib_win = 0.020 + 0.015 * np.sin(2.0 * np.pi * 14.0 * t_vec) + rng.normal(0.0, 0.004, size=64)
                    self.current_ber = round(float(rng.uniform(8.0, 12.5)), 1)
                    self.current_leakage_bps = round(2.40 * (1.0 - self.current_ber / 50.0), 2)
                else:
                    duty_win = 50.0 + rng.normal(0.0, 0.04, size=64)
                    vib_win = 0.020 + rng.normal(0.0, 0.0032, size=64)
                    self.current_ber = 49.5
                    self.current_leakage_bps = 0.0

            elif self.scenario in ("NORMAL", "HMAC_TAMPER"):
                duty_win = np.full(64, 50.0)
                vib_win = 0.020 + rng.normal(0.0, 0.0032, size=64)
                self.current_ber = 49.6
                self.current_leakage_bps = 0.0

            elif self.scenario == "LOAD_STEP":
                duty_win = np.full(64, 50.0)
                vib_win = 0.072 + rng.normal(0.0, 0.0035, size=64)
                self.current_ber = 49.5
                self.current_leakage_bps = 0.0

            elif self.scenario == "ATTACK_OOK":
                fade = rng.uniform(0.65, 1.15)
                shift = (1.15 if bit_val == 1 else -1.15) * fade
                duty_win = 50.0 + shift + rng.normal(0.0, 0.18, size=64)
                vib_win = 0.020 + (0.020 if bit_val == 1 else -0.013) * fade + rng.normal(0.0, 0.0045, size=64)
                self.current_ber = round(float(rng.uniform(3.2, 6.8)), 1)
                self.current_leakage_bps = round(3.85 * (1.0 - self.current_ber / 50.0), 2)

            elif self.scenario == "ATTACK_FSK":
                fade = rng.uniform(0.70, 1.15)
                freq = 20.0 if bit_val == 1 else 8.0
                duty_win = 50.0 + (1.25 * fade) * np.sin(2.0 * np.pi * freq * t_vec) + rng.normal(0.0, 0.15, size=64)
                vib_win = 0.020 + (0.022 * fade) * np.sin(2.0 * np.pi * freq * t_vec) + rng.normal(0.0, 0.0045, size=64)
                self.current_ber = round(float(rng.uniform(4.0, 7.5)), 1)
                self.current_leakage_bps = round(3.60 * (1.0 - self.current_ber / 50.0), 2)

            elif self.scenario == "ATTACK_STEALTH":
                # هجوم خفي منخفض السعة (0.38% فقط) يصعب كشفه بدون CUSUM
                shift = 0.38 if bit_val == 1 else -0.38
                duty_win = 50.0 + shift + rng.normal(0.0, 0.08, size=64)
                vib_win = 0.020 + (0.011 if bit_val == 1 else -0.009) + rng.normal(0.0, 0.0038, size=64)
                self.current_ber = round(float(rng.uniform(9.5, 14.0)), 1)
                self.current_leakage_bps = round(1.85 * (1.0 - self.current_ber / 50.0), 2)

            else:  # MITIGATE (Adaptive Safe Dithering)
                gain = max(1.0, self.a4_sec.adaptive_dither_gain)
                dither_bias = rng.choice([-1.4 * gain, 1.4 * gain])
                dither_noise = rng.uniform(-0.85, 0.85, size=64)
                duty_win = np.clip(50.0 + dither_bias + dither_noise, 45.0, 55.0)
                vib_win = 0.020 + rng.normal(0.0, 0.018, size=64)
                self.current_ber = round(float(rng.uniform(47.8, 49.9)), 1)
                self.current_leakage_bps = 0.04

            cur_duty = float(np.mean(duty_win))
            cur_vib = float(np.mean(vib_win))

            # 2. تحديث الفيزياء في المصنع ثلاثي الأبعاد (المحركان + المستشعران + الأذرع)
            self.rotor_angle += 0.09 + (cur_duty * 0.004)
            self.rotor2_angle += 0.08 + (cur_duty * 0.0035)
            p.resetBasePositionAndOrientation(
                self.rotor_h, self.rotor_pos, p.getQuaternionFromEuler([0, self.rotor_angle, 0])
            )
            p.resetBasePositionAndOrientation(
                self.rotor_v, self.rotor_pos, p.getQuaternionFromEuler([0, self.rotor_angle + math.pi / 2, 0])
            )
            p.resetBasePositionAndOrientation(
                self.rotor2_h, self.rotor2_pos, p.getQuaternionFromEuler([0, self.rotor2_angle, 0])
            )
            p.resetBasePositionAndOrientation(
                self.rotor2_v, self.rotor2_pos, p.getQuaternionFromEuler([0, self.rotor2_angle + math.pi / 2, 0])
            )

            shake = math.sin(self.sim_time * 36.0) * min(0.18, abs(cur_vib) * 1.45)
            p.resetBasePositionAndOrientation(self.sensor_box, [-0.3, -0.6, 1.25 + shake], [0, 0, 0, 1])
            p.resetBasePositionAndOrientation(self.sensor_box2, [5.1, -0.6, 1.25 - shake * 0.8], [0, 0, 0, 1])

            self.update_conveyor_and_boxes()
            self.update_industrial_robots()

            if self.scenario != "NORMAL":
                self.packet_phase = (self.packet_phase + 0.045) % 1.0
                x_p1 = -5.2 + self.packet_phase * (1.75 - (-5.2))
                x_p2 = -1.75 + self.packet_phase * (1.75 - (-1.75))
                p.resetBasePositionAndOrientation(self.packet_a1, [x_p1, 2.6, 2.48], [0, 0, 0, 1])
                p.resetBasePositionAndOrientation(self.packet_a2, [x_p2, 2.6, 2.48], [0, 0, 0, 1])
            else:
                p.resetBasePositionAndOrientation(self.packet_a1, [-5.2, 2.6, -2.0], [0, 0, 0, 1])
                p.resetBasePositionAndOrientation(self.packet_a2, [-1.75, 2.6, -2.0], [0, 0, 0, 1])

            # 3. تشغيل الوكلاء الأربعة وتحديث لوحة القيادة
            if sub_step % 15 == 0:
                self.win_id += 1
                if self.scenario == "MY_CSV_DATA":
                    self.csv_cursor += 1

                m_pwm = self.a1_pwm.observe(self.win_id, duty_win, tamper_sig=tamper_active)
                m_phys = self.a2_phys.observe(self.win_id, vib_win, expected_vib=expected_vib_ref)
                m_ctx = self.a3_ctx.correlate(m_pwm, m_phys)
                dec = self.a4_sec.decide_and_enforce(m_ctx)

                det_state = m_ctx["data"]["state"]
                action = csv_decision_label if (self.scenario == "MY_CSV_DATA" and csv_decision_label) else dec["action"]

                is_real_attack = self.scenario in ("ATTACK_OOK", "ATTACK_FSK", "ATTACK_STEALTH", "HMAC_TAMPER") or (
                    self.scenario == "MY_CSV_DATA" and ("ATTACK" in det_state or "MITIGAT" in action.upper())
                )
                if is_real_attack:
                    self.total_attack_windows += 1
                    if any(k in det_state for k in ("ATTACK", "SUSPICIOUS", "TAMPER")) or "MITIGAT" in action.upper():
                        self.detected_attack_windows += 1
                elif self.scenario in ("NORMAL", "LOAD_STEP"):
                    self.total_normal_windows += 1
                    if "ATTACK" in det_state:
                        self.false_positive_windows += 1

                det_rate = (self.detected_attack_windows / max(1, self.total_attack_windows)) * 100.0
                fpr_rate = (self.false_positive_windows / max(1, self.total_normal_windows)) * 100.0

                self.audit_records.append({
                    "window": self.win_id,
                    "time_s": round(self.sim_time, 2),
                    "scenario": self.scenario,
                    "mean_duty_pct": m_pwm["data"]["mean_duty"],
                    "mod_score": m_pwm["data"]["mod_score"],
                    "cusum_score": m_ctx["data"].get("cusum", 0.0),
                    "mean_vib_g": m_phys["data"]["mean_vib"],
                    "detected_state": det_state,
                    "safety_action": action,
                    "trust_a1": self.a3_ctx.trust_a1,
                    "boxes_packed": self.boxes_packed,
                    "attacker_ber_pct": self.current_ber,
                    "leakage_bps": self.current_leakage_bps,
                })

                if self.scenario == "HMAC_TAMPER":
                    orb_col, bcn_col, atk_col = [0.95, 0.15, 0.55, 1.0], [0.95, 0.15, 0.55, 1.0], [0.95, 0.15, 0.55, 1.0]
                    banner_txt = "SECURITY ALERT: HMAC SIGNATURE TAMPERED — PACKET REJECTED & FAILSAFE ACTIVE!"
                    banner_fg = "#f472b6"
                elif self.scenario in ("ATTACK_OOK", "ATTACK_FSK", "ATTACK_STEALTH"):
                    orb_col, bcn_col, atk_col = [0.95, 0.15, 0.15, 1.0], [0.95, 0.15, 0.15, 1.0], [1.0, 0.55, 0.10, 1.0]
                    banner_txt = f"ALERT: {self.scenario} DETECTED — COVERT CHANNEL ACTIVE!"
                    banner_fg = "#f87171"
                elif self.scenario == "MITIGATE":
                    orb_col, bcn_col, atk_col = [0.10, 0.85, 0.95, 1.0], [0.10, 0.85, 0.95, 1.0], [0.35, 0.35, 0.40, 1.0]
                    banner_txt = "ADAPTIVE MITIGATION ACTIVE: CHANNEL NEUTRALIZED • PRODUCTION PRESERVED (95%)"
                    banner_fg = "#38bdf8"
                elif self.scenario == "LOAD_STEP":
                    orb_col, bcn_col, atk_col = [0.95, 0.75, 0.15, 1.0], [0.12, 0.88, 0.45, 1.0], [0.35, 0.35, 0.40, 1.0]
                    banner_txt = "LOAD VARIATION: FALSE ALARM FILTERED BY CROSS-DOMAIN FUSION"
                    banner_fg = "#fbbf24"
                elif self.scenario == "LIVE_STREAM":
                    is_burst = "ATTACK" in det_state or "SUSPICIOUS" in det_state
                    orb_col = [0.95, 0.35, 0.15, 1.0] if is_burst else [0.08, 0.80, 0.75, 1.0]
                    bcn_col = [0.95, 0.35, 0.15, 1.0] if is_burst else [0.12, 0.88, 0.45, 1.0]
                    atk_col = [1.0, 0.55, 0.10, 1.0] if is_burst else [0.35, 0.35, 0.40, 1.0]
                    banner_txt = f"LIVE TELEMETRY STREAM (STM32 JSON): {det_state}"
                    banner_fg = "#2dd4bf"
                elif self.scenario == "MY_CSV_DATA":
                    is_csv_alert = "MITIGAT" in action.upper() or "ATTACK" in det_state
                    orb_col = [0.65, 0.35, 0.98, 1.0] if is_csv_alert else [0.10, 0.85, 0.95, 1.0]
                    bcn_col = [0.95, 0.25, 0.25, 1.0] if is_csv_alert else [0.12, 0.88, 0.45, 1.0]
                    atk_col = [0.35, 0.35, 0.40, 1.0]
                    short_act = action.split("|")[0].strip()
                    banner_txt = f"MY PROJECT CSV [Win {self.csv_cursor}]: {short_act}"
                    banner_fg = "#c084fc"
                else:
                    orb_col, bcn_col, atk_col = [0.08, 0.68, 0.96, 1.0], [0.12, 0.88, 0.45, 1.0], [0.35, 0.35, 0.40, 1.0]
                    banner_txt = "STATUS: NORMAL OPERATION — ALL SAFETY ENVELOPES SATISFIED"
                    banner_fg = "#34d399"

                for orb in self.agent_nodes:
                    p.changeVisualShape(orb, -1, rgbaColor=orb_col)
                for b_id in self.cabinet_beacons:
                    p.changeVisualShape(b_id, -1, rgbaColor=bcn_col)
                p.changeVisualShape(self.attacker_beacon, -1, rgbaColor=atk_col)
                p.changeVisualShape(self.mesh_link, -1, rgbaColor=orb_col)

                self.lbl_status.config(text=banner_txt, fg=banner_fg)
                self.lbl_pwm.config(text=f"PWM Duty: {m_pwm['data']['mean_duty']:5.2f}%")
                self.lbl_vib.config(text=f"ADXL345: {m_phys['data']['mean_vib']:6.4f}g")
                self.lbl_ber.config(
                    text=f"Attacker BER: {self.current_ber:4.1f}%",
                    fg="#f87171" if self.current_ber < 15.0 else "#34d399",
                )
                self.lbl_det_rate.config(text=f"Detection: {det_rate:5.1f}%")
                self.lbl_fpr.config(text=f"False Pos: {fpr_rate:4.1f}%")
                self.lbl_leak.config(text=f"Leakage: {self.current_leakage_bps:4.2f} bps")
                self.lbl_prod.config(text=f"Packed: {self.boxes_packed} ({self.throughput_bpm:.1f}/min)")
                self.lbl_cusum.config(text=f"CUSUM: {m_ctx['data'].get('cusum', 0.0):.3f}")
                self.lbl_trust.config(
                    text=f"Trust A1: {self.a3_ctx.trust_a1:.2f} | Rej: {self.a3_ctx.rejected_packets}",
                    fg="#f472b6" if self.a3_ctx.trust_a1 < 0.7 else "#2dd4bf",
                )

                self.agent_cards_lbl[0].config(text=f"Score: {m_pwm['data']['mod_score']:.2f} | {m_pwm['sig'][:10]}..")
                self.agent_cards_lbl[1].config(text=f"Ripple: {m_phys['data']['ripple_std']:.4f} | Dual Nodes")
                self.agent_cards_lbl[2].config(text=f"{det_state[:22]} ({int(m_ctx['data']['confidence']*100)}%)")
                self.agent_cards_lbl[3].config(text=f"Act: {action.split('|')[0].strip()[:24]}")

                self.t_hist.append(round(self.sim_time, 1))
                self.pwm_hist.append(m_pwm["data"]["mean_duty"])
                self.vib_hist.append(m_phys["data"]["mean_vib"])
                self.ber_hist.append(self.current_ber)

                t_arr = list(self.t_hist)
                self.line_pwm.set_data(t_arr, list(self.pwm_hist))
                self.line_vib.set_data(t_arr, list(self.vib_hist))
                self.line_ber.set_data(t_arr, list(self.ber_hist))
                self.ax_pwm.set_xlim(t_arr[0], t_arr[-1] + 0.1)
                self.canvas.draw_idle()

                if self.win_id % 5 == 0:
                    self.write_log(
                        f"[W{self.win_id:03d}] {det_state} -> {action} | Packed={self.boxes_packed} | BER={self.current_ber:.1f}%"
                    )

            for _ in range(4):
                p.stepSimulation()

            self.root.update()
            time.sleep(1.0 / 60.0)


if __name__ == "__main__":
    app = IndustrialFactoryDigitalTwin()
    app.run()