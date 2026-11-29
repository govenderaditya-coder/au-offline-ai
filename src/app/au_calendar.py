#!/usr/bin/env python3
"""AU macOS Calendar & Mail integration via AppleScript."""


class AUCalendarEngine:
    """Integrates macOS Calendar.app and Mail.app via AppleScript with SQLite persistence."""

    def __init__(self, db_path: str = None):
        """Initialize the calendar engine, SQLite database, and notes directory."""
        import os

        self.db_path = db_path or os.path.expanduser("~/.offline-ai/calendar.db")
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self.notes_dir = os.path.expanduser("~/Documents/AU_Notes/Calendar")
        os.makedirs(self.notes_dir, exist_ok=True)
        self._init_db()

    def _get_conn(self):
        """Return a configured SQLite connection."""
        import sqlite3

        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        """Create required SQLite tables if they do not exist."""
        with self._get_conn() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS calendar_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    event_date TEXT NOT NULL,
                    start_time TEXT NOT NULL,
                    end_time TEXT NOT NULL,
                    calendar_name TEXT DEFAULT 'Home',
                    location TEXT DEFAULT '',
                    event_type TEXT DEFAULT 'general',
                    synced_to_apple INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS study_sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    schedule_id TEXT DEFAULT '',
                    topic TEXT NOT NULL,
                    event_title TEXT NOT NULL,
                    session_date TEXT NOT NULL,
                    start_time TEXT NOT NULL,
                    duration_min INTEGER NOT NULL,
                    calendar_name TEXT DEFAULT 'Home',
                    synced_to_apple INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS email_drafts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    recipient TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    body TEXT NOT NULL,
                    opened_in_mail INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS study_schedules (
                    id TEXT PRIMARY KEY,
                    topics_json TEXT NOT NULL,
                    hours_per_day REAL NOT NULL,
                    schedule_json TEXT NOT NULL,
                    file_path TEXT DEFAULT '',
                    events_created INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def _query_brain(self, prompt, model="au-assistant:latest"):
        import urllib.request, json
        try:
            data = json.dumps({"model": model, "prompt": prompt, "stream": False}).encode()
            req = urllib.request.Request("http://localhost:11434/api/generate", data=data,
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=120) as resp:
                return json.loads(resp.read().decode()).get("response", "")
        except:
            return "Brain unavailable"

    def _run_applescript(self, script: str, args: list = None, timeout: int = 30) -> dict:
        """Execute an AppleScript via osascript using stdin and optional argv."""
        import subprocess

        cmd = ["osascript", "-"]
        if args:
            cmd.extend([str(a) for a in args])
        try:
            proc = subprocess.run(
                cmd,
                input=script,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            if proc.returncode == 0:
                return {"success": True, "stdout": proc.stdout.strip(), "stderr": proc.stderr.strip()}
            return {
                "success": False,
                "stdout": proc.stdout.strip(),
                "stderr": proc.stderr.strip() or f"osascript exited with code {proc.returncode}",
            }
        except subprocess.TimeoutExpired:
            return {"success": False, "stdout": "", "stderr": "AppleScript execution timed out"}
        except Exception as exc:
            return {"success": False, "stdout": "", "stderr": str(exc)}

    def _parse_date(self, date_str: str):
        """Parse flexible date input into a datetime.date object."""
        from datetime import date, datetime, timedelta

        raw = (date_str or "").strip()
        lower = raw.lower()
        today = date.today()
        if not raw or lower == "today":
            return today
        if lower == "tomorrow":
            return today + timedelta(days=1)
        if lower == "yesterday":
            return today - timedelta(days=1)

        for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d-%m-%Y", "%m/%d/%Y", "%d/%m/%Y", "%b %d, %Y", "%B %d, %Y"):
            try:
                return datetime.strptime(raw, fmt).date()
            except ValueError:
                continue
        raise ValueError(f"Unsupported date format: {date_str!r}. Expected YYYY-MM-DD.")

    def _parse_time(self, time_str: str) -> tuple:
        """Parse flexible time input into (hour, minute, 'HH:MM')."""
        from datetime import datetime

        raw = (time_str or "").strip()
        for fmt in ("%H:%M", "%H:%M:%S", "%I:%M %p", "%I:%M%p", "%I %p", "%I%p"):
            try:
                parsed = datetime.strptime(raw.upper(), fmt)
                return parsed.hour, parsed.minute, f"{parsed.hour:02d}:{parsed.minute:02d}"
            except ValueError:
                continue
        raise ValueError(f"Unsupported time format: {time_str!r}. Expected HH:MM.")

    def _normalize_timestamp(self, raw_ts: str) -> str:
        """Normalize AppleScript 'YYYY-M-D H:M' into 'YYYY-MM-DD HH:MM'."""
        parts = raw_ts.strip().split(" ")
        if len(parts) != 2:
            return raw_ts.strip()
        date_parts = parts[0].split("-")
        time_parts = parts[1].split(":")
        if len(date_parts) != 3 or len(time_parts) != 2:
            return raw_ts.strip()
        try:
            yr, mo, dy = int(date_parts[0]), int(date_parts[1]), int(date_parts[2])
            hr, mn = int(time_parts[0]), int(time_parts[1])
            return f"{yr:04d}-{mo:02d}-{dy:02d} {hr:02d}:{mn:02d}"
        except ValueError:
            return raw_ts.strip()

    def _parse_events_output(self, raw_output: str) -> list:
        """Parse delimited AppleScript event output into structured event dicts."""
        events = []
        if not raw_output:
            return events
        for record in raw_output.split("\x1e"):
            record = record.strip()
            if not record:
                continue
            fields = record.split("\x1f")
            if len(fields) < 5:
                continue
            events.append(
                {
                    "title": fields[0].strip(),
                    "start_time": self._normalize_timestamp(fields[1]),
                    "end_time": self._normalize_timestamp(fields[2]),
                    "location": fields[3].strip(),
                    "calendar": fields[4].strip(),
                }
            )
        events.sort(key=lambda e: (e.get("start_time", ""), e.get("title", "")))
        return events

    def _fetch_events_range(self, days: int) -> dict:
        """Query Calendar.app via AppleScript for events spanning [today 00:00, today + days)."""
        num_days = max(1, int(days))
        script = f'''
tell application "Calendar"
    set today to current date
    set hours of today to 0
    set minutes of today to 0
    set seconds of today to 0
    set rangeEnd to today + ({num_days} * days)
    set recSep to ASCII character 30
    set fldSep to ASCII character 31
    set eventList to {{}}
    repeat with cal in calendars
        set calName to name of cal
        try
            set evts to (every event of cal whose start date >= today and start date < rangeEnd)
            repeat with evt in evts
                set evtTitle to summary of evt
                if evtTitle is missing value then set evtTitle to ""
                set evtLoc to location of evt
                if evtLoc is missing value then set evtLoc to ""
                set sd to start date of evt
                set ed to end date of evt
                set sdStr to (year of sd as string) & "-" & ((month of sd as integer) as string) & "-" & (day of sd as string) & " " & (hours of sd as string) & ":" & (minutes of sd as string)
                set edStr to (year of ed as string) & "-" & ((month of ed as integer) as string) & "-" & (day of ed as string) & " " & (hours of ed as string) & ":" & (minutes of ed as string)
                set end of eventList to (evtTitle & fldSep & sdStr & fldSep & edStr & fldSep & evtLoc & fldSep & calName)
            end repeat
        end try
    end repeat
    set AppleScript's text item delimiters to recSep
    set outText to eventList as text
    set AppleScript's text item delimiters to ""
    return outText
end tell
'''
        res = self._run_applescript(script, timeout=45)
        if not res["success"]:
            return {"success": False, "events": [], "count": 0, "error": res["stderr"]}
        events = self._parse_events_output(res["stdout"])
        return {"success": True, "events": events, "count": len(events)}

    def today_events(self) -> dict:
        """Read today's Calendar.app events via AppleScript."""
        return self._fetch_events_range(1)

    def upcoming_events(self, days: int = 7) -> dict:
        """Get Calendar.app events for the next N days."""
        return self._fetch_events_range(days)

    def add_event(
        self,
        title: str,
        date: str,
        start_time: str = "09:00",
        end_time: str = "10:00",
        calendar: str = "Home",
    ) -> dict:
        """Add a calendar event to Calendar.app via AppleScript and record it in SQLite."""
        from datetime import datetime, timedelta

        try:
            target_date = self._parse_date(date)
            sh, sm, norm_start = self._parse_time(start_time)
            eh, em, norm_end = self._parse_time(end_time)
        except ValueError as exc:
            return {"success": False, "title": title, "date": date, "error": str(exc)}

        start_dt = datetime(target_date.year, target_date.month, target_date.day, sh, sm)
        end_dt = datetime(target_date.year, target_date.month, target_date.day, eh, em)
        if end_dt <= start_dt:
            end_dt = end_dt + timedelta(days=1)

        cal_name = (calendar or "Home").strip() or "Home"
        norm_date = target_date.strftime("%Y-%m-%d")

        script = '''
on run argv
    set evtTitle to item 1 of argv
    set calName to item 2 of argv
    set sYear to (item 3 of argv) as integer
    set sMonth to (item 4 of argv) as integer
    set sDay to (item 5 of argv) as integer
    set sHour to (item 6 of argv) as integer
    set sMin to (item 7 of argv) as integer
    set eYear to (item 8 of argv) as integer
    set eMonth to (item 9 of argv) as integer
    set eDay to (item 10 of argv) as integer
    set eHour to (item 11 of argv) as integer
    set eMin to (item 12 of argv) as integer

    set startD to current date
    set day of startD to 1
    set year of startD to sYear
    set month of startD to sMonth
    set day of startD to sDay
    set hours of startD to sHour
    set minutes of startD to sMin
    set seconds of startD to 0

    set endD to current date
    set day of endD to 1
    set year of endD to eYear
    set month of endD to eMonth
    set day of endD to eDay
    set hours of endD to eHour
    set minutes of endD to eMin
    set seconds of endD to 0

    tell application "Calendar"
        set targetCal to missing value
        if exists calendar calName then
            set targetCal to calendar calName
        else
            try
                set targetCal to first calendar whose writable is true
            on error
                set targetCal to first calendar
            end try
        end if
        tell targetCal
            make new event with properties {summary:evtTitle, start date:startD, end date:endD}
        end tell
        return name of targetCal
    end tell
end run
'''
        args = [
            title,
            cal_name,
            start_dt.year,
            start_dt.month,
            start_dt.day,
            start_dt.hour,
            start_dt.minute,
            end_dt.year,
            end_dt.month,
            end_dt.day,
            end_dt.hour,
            end_dt.minute,
        ]
        res = self._run_applescript(script, args=args, timeout=30)
        actual_cal = res["stdout"] if res["success"] and res["stdout"] else cal_name
        created_at = datetime.now().isoformat(timespec="seconds")

        with self._get_conn() as conn:
            conn.execute(
                """
                INSERT INTO calendar_events
                (title, event_date, start_time, end_time, calendar_name, synced_to_apple, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (title, norm_date, norm_start, norm_end, actual_cal, 1 if res["success"] else 0, created_at),
            )
            conn.commit()

        result = {"success": res["success"], "title": title, "date": norm_date}
        if not res["success"]:
            result["error"] = res["stderr"]
        return result

    def schedule_study(
        self,
        topic: str,
        date: str,
        start_time: str = "09:00",
        duration_min: int = 60,
    ) -> dict:
        """Create a study block event in Calendar.app and log the session in SQLite."""
        from datetime import datetime, timedelta

        try:
            target_date = self._parse_date(date)
            sh, sm, norm_start = self._parse_time(start_time)
        except ValueError as exc:
            return {
                "success": False,
                "event_title": f"Study: {topic}",
                "date": date,
                "duration_min": int(duration_min),
                "error": str(exc),
            }

        dur = max(5, int(duration_min))
        start_dt = datetime(target_date.year, target_date.month, target_date.day, sh, sm)
        end_dt = start_dt + timedelta(minutes=dur)
        norm_date = target_date.strftime("%Y-%m-%d")
        end_time_str = end_dt.strftime("%H:%M")
        event_title = f"Study: {topic}"

        add_res = self.add_event(
            title=event_title,
            date=norm_date,
            start_time=norm_start,
            end_time=end_time_str,
            calendar="Home",
        )

        created_at = datetime.now().isoformat(timespec="seconds")
        with self._get_conn() as conn:
            conn.execute(
                """
                INSERT INTO study_sessions
                (topic, event_title, session_date, start_time, duration_min, calendar_name, synced_to_apple, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    topic,
                    event_title,
                    norm_date,
                    norm_start,
                    dur,
                    "Home",
                    1 if add_res["success"] else 0,
                    created_at,
                ),
            )
            conn.commit()

        result = {
            "success": add_res["success"],
            "event_title": event_title,
            "date": norm_date,
            "duration_min": dur,
        }
        if not add_res["success"] and "error" in add_res:
            result["error"] = add_res["error"]
        return result

    def draft_email(self, to: str, subject: str, body: str) -> dict:
        """Open a new draft email in Mail.app via AppleScript and log it in SQLite."""
        from datetime import datetime

        to_addr = (to or "").strip()
        subj = subject or ""
        msg_body = body or ""

        script = '''
on run argv
    set toAddr to item 1 of argv
    set subj to item 2 of argv
    set msgBody to item 3 of argv
    tell application "Mail"
        set newMsg to make new outgoing message with properties {subject:subj, content:msgBody & return & return, visible:true}
        tell newMsg
            if toAddr is not "" then
                make new to recipient at end of to recipients with properties {address:toAddr}
            end if
        end tell
        activate
    end tell
    return "ok"
end run
'''
        res = self._run_applescript(script, args=[to_addr, subj, msg_body], timeout=30)
        created_at = datetime.now().isoformat(timespec="seconds")

        with self._get_conn() as conn:
            conn.execute(
                """
                INSERT INTO email_drafts (recipient, subject, body, opened_in_mail, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (to_addr, subj, msg_body, 1 if res["success"] else 0, created_at),
            )
            conn.commit()

        result = {"success": res["success"], "to": to_addr, "subject": subj}
        if not res["success"]:
            result["error"] = res["stderr"]
        return result

    def _build_fallback_schedule(self, topics: list, hours_per_day: float, start_date) -> list:
        """Deterministically distribute topics across 7 days when LLM output is unavailable."""
        from datetime import datetime, timedelta

        clean_topics = [str(t).strip() for t in topics if str(t).strip()]
        total_min_per_day = max(30, int(round(hours_per_day * 60)))
        schedule = []
        topic_idx = 0

        for day_offset in range(7):
            day_date = (start_date + timedelta(days=day_offset)).strftime("%Y-%m-%d")
            remaining = total_min_per_day
            cursor = datetime.combine(start_date + timedelta(days=day_offset), datetime.min.time()).replace(
                hour=9, minute=0
            )
            while remaining >= 30:
                block_min = 60 if remaining >= 60 else remaining
                topic = clean_topics[topic_idx % len(clean_topics)]
                topic_idx += 1
                schedule.append(
                    {
                        "day": day_offset + 1,
                        "date": day_date,
                        "topic": topic,
                        "start_time": cursor.strftime("%H:%M"),
                        "duration_min": block_min,
                    }
                )
                remaining -= block_min
                cursor = cursor + timedelta(minutes=block_min + 15)
        return schedule

    def _parse_brain_schedule(self, raw_response: str, topics: list, hours_per_day: float, start_date) -> list:
        """Parse and validate JSON study schedule returned by _query_brain."""
        import json
        import re
        from datetime import timedelta

        if not raw_response or raw_response.strip() == "Brain unavailable":
            return []

        cleaned = re.sub(r"```(?:json)?|```", "", raw_response).strip()
        start_idx = cleaned.find("[")
        end_idx = cleaned.rfind("]")
        if start_idx == -1 or end_idx == -1 or end_idx <= start_idx:
            return []

        try:
            items = json.loads(cleaned[start_idx : end_idx + 1])
        except Exception:
            return []

        if not isinstance(items, list) or not items:
            return []

        valid = []
        valid_dates = {(start_date + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(7)}
        for idx, item in enumerate(items):
            if not isinstance(item, dict):
                continue
            topic = str(item.get("topic") or "").strip()
            if not topic:
                topic = str(topics[idx % len(topics)]).strip()
            raw_date = str(item.get("date") or "").strip()
            if raw_date not in valid_dates:
                day_num = item.get("day", (idx % 7) + 1)
                try:
                    day_int = max(1, min(7, int(day_num)))
                except Exception:
                    day_int = (idx % 7) + 1
                raw_date = (start_date + timedelta(days=day_int - 1)).strftime("%Y-%m-%d")
            raw_time = str(item.get("start_time") or "09:00").strip()
            try:
                _, _, norm_time = self._parse_time(raw_time)
            except ValueError:
                norm_time = "09:00"
            try:
                dur = max(15, min(240, int(item.get("duration_min", 60))))
            except Exception:
                dur = 60
            day_offset = (self._parse_date(raw_date) - start_date).days + 1
            valid.append(
                {
                    "day": day_offset,
                    "date": raw_date,
                    "topic": topic,
                    "start_time": norm_time,
                    "duration_min": dur,
                }
            )
        return valid

    def _save_schedule_markdown(self, schedule_id: str, topics: list, hours_per_day: float, schedule: list) -> str:
        """Write a markdown summary of the weekly study schedule to ~/Documents/AU_Notes/Calendar/."""
        import os
        from datetime import datetime

        filename = f"study_schedule_{schedule_id}.md"
        filepath = os.path.join(self.notes_dir, filename)
        lines = [
            f"# Weekly Study Schedule ({schedule_id})",
            f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"Hours per day: {hours_per_day}",
            f"Topics: {', '.join(str(t) for t in topics)}",
            "",
            "| Day | Date | Start | Duration (min) | Topic | Calendar Synced |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
        for item in schedule:
            synced = "Yes" if item.get("created") else "No"
            lines.append(
                f"| {item.get('day')} | {item.get('date')} | {item.get('start_time')} | "
                f"{item.get('duration_min')} | {item.get('topic')} | {synced} |"
            )
        with open(filepath, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
        return filepath

    def study_schedule_week(self, topics: list, hours_per_day: float = 4.0) -> dict:
        """Generate a 7-day study schedule, create Calendar events, and save artifacts."""
        import json
        from datetime import date, datetime, timedelta

        clean_topics = [str(t).strip() for t in (topics or []) if str(t).strip()]
        if not clean_topics:
            return {"success": False, "schedule": [], "events_created": 0, "error": "No topics provided"}

        hours = max(0.5, min(16.0, float(hours_per_day)))
        start_date = date.today()
        end_date = start_date + timedelta(days=6)

        prompt = (
            "Create a 7-day study schedule as a raw JSON array (no markdown).\n"
            f"Start date: {start_date.strftime('%Y-%m-%d')}, End date: {end_date.strftime('%Y-%m-%d')}.\n"
            f"Hours per day: {hours}.\n"
            f"Topics: {json.dumps(clean_topics)}.\n"
            "Each element must be an object with keys: "
            '"day" (1-7), "date" ("YYYY-MM-DD"), "topic" (string), '
            '"start_time" ("HH:MM" 24h), "duration_min" (integer 30-120).\n'
            "Schedule sessions starting at 09:00 with 15-minute breaks between blocks."
        )

        brain_resp = self._query_brain(prompt)
        planned = self._parse_brain_schedule(brain_resp, clean_topics, hours, start_date)
        if not planned:
            planned = self._build_fallback_schedule(clean_topics, hours, start_date)

        schedule_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        final_schedule = []
        events_created = 0

        for session in planned:
            res = self.schedule_study(
                topic=session["topic"],
                date=session["date"],
                start_time=session["start_time"],
                duration_min=session["duration_min"],
            )
            created = bool(res.get("success"))
            if created:
                events_created += 1
            entry = {
                "day": session["day"],
                "date": session["date"],
                "topic": session["topic"],
                "start_time": session["start_time"],
                "duration_min": session["duration_min"],
                "event_title": res.get("event_title", f"Study: {session['topic']}"),
                "created": created,
            }
            final_schedule.append(entry)

        md_path = self._save_schedule_markdown(schedule_id, clean_topics, hours, final_schedule)
        created_at = datetime.now().isoformat(timespec="seconds")

        with self._get_conn() as conn:
            conn.execute(
                """
                INSERT INTO study_schedules
                (id, topics_json, hours_per_day, schedule_json, file_path, events_created, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    schedule_id,
                    json.dumps(clean_topics),
                    hours,
                    json.dumps(final_schedule),
                    md_path,
                    events_created,
                    created_at,
                ),
            )
            conn.commit()

        return {
            "success": events_created > 0,
            "schedule": final_schedule,
            "events_created": events_created,
        }
