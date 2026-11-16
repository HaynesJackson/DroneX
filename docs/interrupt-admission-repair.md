# Minimal second-interrupt admission repair for #84

Prepared separately from operator UI PR #130 for the #84 owner to review. UI gating alone cannot prevent direct /command calls from nesting interrupts or overwriting the controller's single pending-command slot.

Transit/investigate admission now requires searching, no pending evidence/command and no current transit/investigate task. Rejections return 409 without changing the command ID, pending command, task or last accepted guidance. Handlers recheck state to cover a detection/state change after admission and report processed/no_change if the command can no longer be applied.

Four focused Python tests pass: pending-slot preservation, rejecting active states/detection, detecting transit even while mission state says searching, and the handler race guard. This does not implement the remainder of the task execution core, modifiers or active-area guidance.

Reproduce on main: during investigating, POST another investigate/transit and observe acceptance; or send two before the controller consumes the first. With this repair the second request returns 409, preserving the first command. Full #84 acceptance and independent Webots review remain the owner's responsibility.
