# Decentralized Multi-Agent AI for Industrial IoT Security

A 3D physics-based Digital Twin and decentralized multi-agent security framework for the collaborative detection and safety-aware mitigation of Pulse-Width Modulation (PWM) covert channels in Industrial IoT (IIoT) environments.

## Overview

Industrial IoT actuators rely on continuous physical control signals such as PWM to regulate motor speed and mechanical behavior. Attackers who compromise local firmware or control interfaces can exploit subtle variations in PWM duty cycles or frequencies to exfiltrate sensitive data across air-gapped environments via physical side channels (such as mechanical vibration), without triggering conventional network-based intrusion detection systems.

This project simulates a smart factory environment using **PyBullet** for 3D rigid-body physics and **Tkinter/Matplotlib** for real-time telemetry, demonstrating how four lightweight, decentralized agents collaborate to distinguish malicious covert modulation from legitimate mechanical load variations while preserving local actuator safety.

## System Architecture

The framework distributes monitoring, correlation, and enforcement across four autonomous agents authenticated via lightweight **HMAC-SHA256** signatures:
