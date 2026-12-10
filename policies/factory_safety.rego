package factorymind.safety

default allow = false

# Tier 1 Read-Only Agents (Monitoring, QC read)
allow {
    input.agent == "monitoring"
    input.action == "read_telemetry"
}

# Tier 2 Compensable Actions (Inventory soft reservation, sensor calibration WO)
allow {
    input.agent == "inventory"
    input.action == "soft_reserve_spare"
    input.quantity > 0
    input.quantity <= 5
}

allow {
    input.agent == "physics_monitor"
    input.action == "create_calibration_wo"
}

# Tier 3 High-Risk Actuation requires valid Human Approval Token + Safe Physical Envelope
allow {
    input.agent in ["orchestrator", "planning", "pdm"]
    input.action in ["set_speed", "reroute_order", "start_maintenance"]
    input.has_human_approval_token == true
    not violates_envelope
}

violates_envelope {
    input.action == "set_speed"
    input.requested_rpm > input.max_safe_rpm
}

violates_envelope {
    input.action == "set_speed"
    input.requested_rpm < input.min_safe_rpm
}

# Prompt Injection / Taint Barrier (CaMeL)
deny_reason["PROMPT_INJECTION_TAINT_DETECTED"] {
    input.tainted_free_text == true
}

deny_reason["EXCEEDS_TIER0_RPM_CEILING"] {
    input.action == "set_speed"
    input.requested_rpm > input.max_safe_rpm
}

deny_reason["MISSING_HUMAN_APPROVAL_TOKEN"] {
    input.action in ["set_speed", "reroute_order", "start_maintenance"]
    input.has_human_approval_token != true
}

deny_reason["INSUFFICIENT_ROLE_PRIVILEGE"] {
    input.agent == "monitoring"
    input.action != "read_telemetry"
}
