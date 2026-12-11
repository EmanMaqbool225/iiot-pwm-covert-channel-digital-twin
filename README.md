# Decentralized Multi-Agent AI for Industrial IoT Security

A 3D physics-based Digital Twin and decentralized multi-agent security framework for the collaborative detection and safety-aware mitigation of Pulse-Width Modulation (PWM) covert channels in Industrial IoT (IIoT) environments.

## Overview

Industrial IoT actuators rely on continuous physical control signals such as PWM to regulate motor speed and mechanical behavior. Attackers who compromise local firmware or control interfaces can exploit subtle variations in PWM duty cycles or frequencies to exfiltrate sensitive data across air-gapped environments via physical side channels (such as mechanical vibration), without triggering conventional network-based intrusion detection systems.

This project simulates a smart factory environment using **PyBullet** for 3D rigid-body physics and **Tkinter/Matplotlib** for real-time telemetry, demonstrating how four lightweight, decentralized agents collaborate to distinguish malicious covert modulation from legitimate mechanical load variations while preserving local actuator safety.

## System Architecture

The framework distributes monitoring, correlation, and enforcement across four autonomous agents authenticated via lightweight **HMAC-SHA256** signatures:
1. **PWM Monitoring Agent (`A1_PWM_MONITOR`):** Analyzes high-frequency PWM control windows to extract duty-cycle jitter, bias, step deltas, and Fast Fourier Transform (FFT) spectral peaks.
2. **Physical Sensing Agent (`A2_PHYS_SENSOR`):** Monitors simulated ADXL345 accelerometer vibration telemetry to capture high-frequency physical ripple and residual deviations from expected baseline dynamics.
3. **Context and Correlation Agent (`A3_CONTEXT_FUSION`):** Verifies inter-agent HMAC-SHA256 signatures and fuses cyber-control evidence with physical vibration telemetry to differentiate between `COVERT_PWM_ATTACK` and `NORMAL_LOAD_STEP`.
4. **Security and Safety Agent (`A4_SECURITY_GUARD`):** Enforces operational safety envelopes (45%–55% duty cycle) and applies bounded safe-dithering mitigation to neutralize covert channel leakage (raising attacker Bit Error Rate to ~49%) without interrupting physical production.

## Key Features

* **3D Smart Factory Digital Twin:** Real-time PyBullet simulation featuring an industrial PWM-driven motor/fan actuator, ADXL345 vibration sensor node, air-gap covert receiver node, conveyor belt, and dual KUKA IIWA robotic arms executing synchronized pick-and-place operations via Inverse Kinematics.
* **Cross-Domain Anomaly Correlation:** Eliminates false positives during legitimate mechanical load shifts by requiring correlated anomalies across both electrical PWM signals and physical vibration domains.
* **Safety-Aware Mitigation:** Neutralizes OOK and FSK covert modulation using bounded frequency/duty dithering while strictly respecting actuator physical safety thresholds.
* **CSV Telemetry Replay & Audit Export:** Supports replaying external experimental datasets (`pwm_signal.csv`, `vibration_data.csv`, `security_response.csv`) and exporting timestamped security audit logs.

## Project Structure

```text
iiot-pwm-covert-channel-digital-twin/
├── iiot_factory_digital_twin.py   # Main 3D simulation, multi-agent engine, and live dashboard
├── requirements.txt               # Python dependencies
├── README.md                      # Project documentation
└── results/                       # Optional folder for replaying external CSV datasets
    └── attack/
        ├── pwm_signal.csv
        ├── vibration_data.csv
        └── security_response.csv
