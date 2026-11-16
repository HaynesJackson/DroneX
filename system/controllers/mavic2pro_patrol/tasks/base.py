"""Task interface. A task is a behavior the drone runs every tick until done."""


class Task:
    name = "task"   # published to the UI as current_task / task_stack

    def step(self, drone):
        """
        Run one steering update.
        Returns:
            (yaw_disturbance, pitch_disturbance, done)
        """
        raise NotImplementedError

    def progress(self):
        """Saved progress as JSON-safe values, published as /state.current_task_progress."""
        return {}
