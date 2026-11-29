from backend.core.helpers import ApiError
from backend.db.database import Database
from backend.schemas.watchdog import WatchdogProjectSettings, WatchdogSettingsUpdate


class WatchdogSettingsStore:
    def __init__(self, database: Database, defaults: WatchdogProjectSettings) -> None:
        self.database = database
        self.defaults = defaults

    def settings(self, project_id: str, user_id: str) -> WatchdogProjectSettings:
        with self.database.connection() as conn:
            row = conn.execute(
                """SELECT s.enabled,s.triage_model,s.cooldown_seconds
                FROM remote_projects p LEFT JOIN watchdog_project_settings s ON s.project_id=p.id
                WHERE p.id=%s AND p.user_id=%s""",
                (project_id, user_id),
            ).fetchone()
        if row is None:
            raise ApiError(404, "not_found", "Project not found.")
        if row["enabled"] is None:
            return self.defaults
        return WatchdogProjectSettings(
            enabled=row["enabled"],
            triage_model=row["triage_model"],
            cooldown_seconds=row["cooldown_seconds"],
        )

    def update_settings(
        self,
        project_id: str,
        user_id: str,
        update: WatchdogSettingsUpdate,
    ) -> WatchdogProjectSettings:
        with self.database.connection() as conn:
            row = conn.execute(
                "SELECT id FROM remote_projects WHERE id=%s AND user_id=%s FOR UPDATE",
                (project_id, user_id),
            ).fetchone()
            if row is None:
                raise ApiError(404, "not_found", "Project not found.")
            row = conn.execute(
                """SELECT enabled,triage_model,cooldown_seconds
                FROM watchdog_project_settings WHERE project_id=%s""",
                (project_id,),
            ).fetchone()
            current = (
                self.defaults
                if row is None
                else WatchdogProjectSettings(
                    enabled=row["enabled"],
                    triage_model=row["triage_model"],
                    cooldown_seconds=row["cooldown_seconds"],
                )
            )
            values = current.model_copy(update=update.model_dump(exclude_none=True))
            conn.execute(
                """INSERT INTO watchdog_project_settings(project_id,enabled,triage_model,cooldown_seconds)
                VALUES (%s,%s,%s,%s)
                ON CONFLICT(project_id) DO UPDATE SET enabled=EXCLUDED.enabled,
                triage_model=EXCLUDED.triage_model,cooldown_seconds=EXCLUDED.cooldown_seconds,updated_at=now()""",
                (
                    project_id,
                    values.enabled,
                    values.triage_model,
                    values.cooldown_seconds,
                ),
            )
            if current.enabled and not values.enabled:
                conn.execute(
                    """UPDATE watchdog_file_states
                    SET generation=generation+1,suppressed=true WHERE project_id=%s""",
                    (project_id,),
                )
        return values
