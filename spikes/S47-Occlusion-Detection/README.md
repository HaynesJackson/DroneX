# S47: Occlusion Detection for Coverage Grid

Owner: Shubham Belakone

Issue: #47

## Question
Can the drone tell when something like a tree is blocking its view of the ground?
And does checking this every step slow the drone down?

## What I Used
I put a Lidar on the Mavic 2 Pro in Webots and pointed it straight down. It shoots
an 8 x 8 grid of beams (64 total) at the ground. I read it with a Python controller.

## What I Did
I made the drone hover at 3 m and put a 1 m tall box next to it to act like a tree.
For each beam, the code figures out how far the ground should be. If the beam stops
way earlier than that, something is blocking it, so that spot gets marked with #.
If it reaches the ground, it gets a dot.

I also timed how long the check takes each step. Then I ran it once with the check
on and once with it off to see if the sim slowed down.

## Evidence
- controllers/s47_occlusion/s47_occlusion.py (my code)
- worlds/mavic_S47.wbt (world with the lidar and box)

Check on (grid and timing):

![Check on](Screenshot_check_on.png)

Check off (sim speed without the check):

![Check off](Screenshot_check_off.png)

## Results
- The box showed up as blocked spots (around 6 to 8 out of 64). Everything else was clear.
- The blocked spots moved a bit as the drone drifted, so it really tracks what's below.
- The check only took about 0.2 ms per step. Webots steps are 8 ms, so that's tiny.
- Sim speed was 0.93x with the check on and 0.93x with it off. No difference.

## What I Learned
- Pointing a lidar down works well for finding spots the camera can't see.
- Running the check every step is cheap and doesn't hurt flight performance.
- More beams would take a little longer, but it should still be fast.
- The drone still drifts while hovering, so it needs position hold later.

## Decision
Use. The check is cheap enough to run every step. Next step is connecting it to the
coverage grid (#46) so blocked spots don't get marked as searched.