# S06: Obstacle Detection with Lidar
Owner: Shubham Belakone
Capability: 6. Obstacle detection and avoidance

## Question
Can the drone use a lidar to see obstacles in its path?

## What I Used
I added a Lidar sensor to the Mavic 2 Pro in Webots (in the bodySlot) and read it
with a Python controller. I set it to scan a full circle with 360 beams and a range
of 0.3 to 10 m.

## What I Did
I put a tall wooden box next to the drone. The drone takes off and hovers at about
1 m. Every second, the code checks all the lidar beams, finds the closest thing it
hit, and prints "Obstacle ahead" with the distance. If nothing is hit, it prints
"Path is clear".

## Evidence
- controllers/s06_lidar/s06_lidar.py (my code)
- worlds/mavic_S06.wbt (the world with the lidar and box)
- Demo video (lidar rays and console): https://drive.google.com/file/d/1q3WfA3JQCBg4DmFx1_mSC4pRE32-lZ4o/view?usp=sharing

## Results
- The lidar picked up the wooden box, and the distance kept going down as the drone
  drifted closer to it (0.78, 0.69, 0.59 m).
- At takeoff it also saw a small cardboard box about 1.1 m away.
- Sometimes it said "Path is clear" even when the box was close, so the detection
  wasn't perfect.

## What I Learned
- The lidar works on the Mavic and gives pretty accurate distances.
- The drone slowly drifts while hovering because nothing holds it in one spot.
  Because of this, the lidar beams don't always hit the box, which is why I saw
  some gaps.
- If something is closer than 0.3 m (the min range), the lidar can't see it and it
  shows up as "clear". Later on we need to treat that as "too close", not "safe".
- To actually avoid obstacles, the drone needs to hold its position first. The
  avoidance part is covered in spike 13-2.

## Decision
Extend. The lidar can detect obstacles, but it needs position hold and should be
combined with the avoidance from 13-2 before we can really depend on it.
