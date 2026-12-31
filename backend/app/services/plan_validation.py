"""Validate generated plan structure before the UI consumes it."""


def valid_plan(plan):
    if not isinstance(plan, list) or len(plan) != 7:
        return False
    for day in plan:
        if not isinstance(day, dict):
            return False
        for field in ('focus', 'why', 'deliverable', 'interview_prompt'):
            if not isinstance(day.get(field), str) or not day[field].strip():
                return False
        tasks = day.get('tasks')
        if not isinstance(tasks, list) or not 2 <= len(tasks) <= 3:
            return False
        if any(not isinstance(task, str) or not task.strip() for task in tasks):
            return False
    return True
