"""Checkpoint expectations evaluated after each artificial intervention settles."""
CHECKPOINTS = (
    ('initial_hidden',60,'absent'),
    ('los_entry',120,'los'),
    ('hidden_health_intervention',180,'los_masked'),
    ('los_to_radar',240,'radar'),
    ('radar_exit',360,'absent_memory'),
    ('reacquisition',480,'los'),
    ('hide_before_death',600,'absent_memory'),
    ('outside_vision_death',720,'hidden_death_memory'),
    ('new_enemy_after_death',840,'new_los'),
    ('allied_vision_control',930,'absent'),
    ('allied_vision_only',1020,'shared_los'),
)
END_FRAME = 1110
