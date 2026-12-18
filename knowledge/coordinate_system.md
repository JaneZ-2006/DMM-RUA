{
  "schema_version": 1,
  "calibration_id": null,
  "identity": {
    "robot_id": null,
    "firmware": null,
    "sdk_version": null,
    "code_revision": null,
    "arm": null,
    "tool": null
  },
  "units": {
    "length": "m",
    "angle": "rad",
    "time": "s",
    "volume": "mL",
    "quaternion": "xyzw"
  },
  "frames": {
    "arm_reference": null,
    "axes": null,
    "joint_order": null,
    "T_ee_tcp": null,
    "T_arm_base_provider": null,
    "T_base_head_provider": null,
    "T_left_ee_wrist": null,
    "T_right_ee_wrist": null
  },
  "cameras": {
    "head": {
      "K": null,
      "distortion": null,
      "resolution_px": null,
      "depth_scale_to_m": null,
      "rgb_depth_registration": null
    },
    "left_wrist": {
      "K": null,
      "distortion": null,
      "resolution_px": null,
      "depth_scale_to_m": null,
      "rgb_depth_registration": null
    },
    "right_wrist": {
      "K": null,
      "distortion": null,
      "resolution_px": null,
      "depth_scale_to_m": null,
      "rgb_depth_registration": null
    }
  },
  "stations": {
    "A": {
      "map_id": null,
      "xy_yaw": null,
      "local_reference": null,
      "repeatability_m_rad": null
    },
    "B": {
      "map_id": null,
      "xy_yaw": null,
      "local_reference": null,
      "repeatability_m_rad": null
    }
  },
  "bottles": {
    "blue": {
      "T_tray_A_bottle": null,
      "T_ee_bottle": null,
      "spout_in_ee_m": null,
      "fill_range_mL": null
    },
    "red": {
      "T_tray_A_bottle": null,
      "T_ee_bottle": null,
      "spout_in_ee_m": null,
      "fill_range_mL": null
    },
    "green": {
      "T_tray_A_bottle": null,
      "T_ee_bottle": null,
      "spout_in_ee_m": null,
      "fill_range_mL": null
    },
    "yellow": {
      "T_tray_A_bottle": null,
      "T_ee_bottle": null,
      "spout_in_ee_m": null,
      "fill_range_mL": null
    }
  },
  "cylinder": {
    "rim_in_tray_B_m": null,
    "inner_diameter_m": null,
    "capacity_mL": null,
    "graduation_mL": null,
    "upright_check": null
  },
  "liquid_readout": {
    "camera": null,
    "view_reference": null,
    "levels_px_mL": [],
    "error_bound_mL": null,
    "settling_s": null,
    "color_models": {
      "blue": null,
      "red": null,
      "green": null
    }
  },
  "pour_profiles": [],
  "controller": {
    "limits_source": null,
    "stop_procedure": null,
    "observation_ttl_s": null,
    "validator": null
  },
  "evidence": []
}
