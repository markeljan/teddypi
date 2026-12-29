# Camera and head

`teddyd` is the only owner of the camera and of the head servos.

## Pictures

The capture thread reads the USB camera (640x480, `TEDDYPI_CAMERA_FPS`, default 30) and writes every frame to shared memory.
Any process reads the newest one with `core.feed.Eye("head").latest()` in about 0.1 ms, without asking teddyd. A snapshot,
a scan or a burst through the socket gives JPEG files in `/run/teddypi` (the last 40 are kept).
`TEDDYPI_MAINS_HZ` (60, in Europe 50) keeps the stripes of flickering lamps out of the pictures.

Every frame carries when it was read (`captured_monotonic_s`, `captured_epoch_s`; the time it left the USB buffer, **not**
the exposure) and where the head was told to look (`head_deg`, `head_pose_known`, `head_moving`). A frame read while the
head moves, settles or could still be in the USB buffer is labelled moving. Nobody waits for the camera: "newer than" is a
filter, and a camera that stopped gives a clear error instead of an old picture.

## Where his camera looks

`data/camera_calibration.npz` has his own lens and how the camera sits on his head, both measured on him on 2026-12-28 (the
maker's numbers made every angle 1.28 times too wide). It looks **14.5 degrees further down than his head points**, and the
middle of the lens is not the middle of the picture. So with his head straight he sees from 6 degrees above the horizon to
46 below, 43 to the left and 33 to the right: the floor from 31 cm before his toes on, and of people only the legs. When he
looks around or for somebody he holds his head at 15 degrees (`motion/around.py`, `LEVEL_DEG`), and in front of somebody as
far up as it goes. When he looks where he can walk it is at -16 (`motion/way.py`): the floor from 15 cm before his toes to
1.9 m.

Nobody has to know this: `motion/neck.py`'s `Lens` turns points of the picture into directions as his head has them, and back,
and `motion/around.py` (`sight`, `bearing`) into directions of the room.

## The neck

The head servos have no sensor, and the pan servo ran to one side and stuck there until it broke (December 2026). So:

- Pan is on only with `TEDDYPI_PAN=1` in `/home/pi/teddypi/.env` (the owner's word, 2026-12-23: carefully, never hard to one
  side; the servo has not been replaced). Tilt works.
- A look is one timed turn for each axis, tilt first, within the limits: 15 ms a degree (the setting "neck speed") and 0.4 s
  at least, from one far side to the other too. He made that himself on 2026-12-28, because small steps stutter.
  Pan rests before a turn if needed. Where he tries how far his head goes, or whether a freed axis follows, he still goes in
  small steps. The camera compares a still view before the turn with fresh pictures after it settles.
- As long as its pulse says further than something in its way lets it go, the end of the servo most likely, the servo pushes
  on against that. How far the head went does not tell it: it goes 0.9 degrees for each one that the servo is told, and where
  it turns back the gears swallow 1 to 2 (measured on 2026-12-28). But a head that hangs free follows a small step back at
  once (2.5 to 4 of 4 degrees), and one that is pressed against something does not (0 to 0.2). So he tries that step
  where a turn falls short, and the first time that he looks further to that side than he ever has (`clear` in `neck.json`).
  If the head does not follow by 1.2 degrees he goes on back until it does. Then he says how far it goes, and goes no further
  until he starts anew or somebody sets another limit. A turn that gets nowhere where the head has always gone locks that axis.
- After a turn so wide that the pictures before and after it have nothing in common he knows the place by one of the last six
  pictures that he kept. Has he none from there since his body last turned, another view is enough: his head has turned, and
  he reckons that it went as far as it always goes. Where it does not look as it did, that same small step back tells.
- A stop or a newer look holds the head where it is on its way, within 40 ms.
- The head does not stay far to one side: after a glance further than 12 degrees it looks ahead again within 8 seconds.
  Where somebody asked him to look he does so for a minute and then comes back to 10 degrees, where his neck may stay. More
  than his range (`state()["head"]["range_deg"]`) is a job for the body (`turn_body_deg`; asked to look further, he says
  so). `motion/around.py` looks to both sides and makes one wide picture of it.
- The range is 80 degrees to each side (tried on him on 2026-12-28, short of the end) until somebody sets another limit
  ("neck sideways"), or he has found out how far it really goes: `tools/neck_range.py`, or `BodyClient.explore_neck("left")`
  when his human asks for it (the owner, 2026-12-23: it goes further, he may try, but not too far). From 20 degrees he goes
  on 3 at a time, to that limit (40 where it is less). A step of which the camera sees less than two thirds ended at
  something: back at once, and from then on he stays 4 degrees short of it. Dark, pushed, stopped or overruled, he knows no
  more than before. What he found is in `neck.json`; other programs ask `neck.limits()`.
- Whether the lens data and the degrees of the neck are right, `tools/neck_lens.py` finds out from fifteen small looks at the
  room, and nothing has to be measured for it: for a new neck servo, another camera, or when camera and neck don't agree.
- Somebody who carries him, or stands up in front of him, changes the view like a servo that shoots off. That is probably
  how his sound tilt servo came to be locked on 2026-12-23. So he starts only while the view holds still. After a step that
  looks wrong the head goes back; when the old view does not return, a small step the other way shows whether the head
  still follows. If not, or if it shoots off twice, that axis is locked, also after a restart. He says so (`warn`). Where
  he sees too little to tell, a wall or a dark room, a look ends without a lock, and he does not turn his head aside at all.
- Only his human takes a lock off, after looking at the neck, by telling him that it is free: `BodyClient.free_neck()`.
  He goes a step beyond the middle and back with every axis that was locked, and what still does not follow is locked
  again. While the camera sees nothing he leaves the lock on. Then `looked` has `freed`.
- `looked` on the bus tells how a look went, also one that was overruled.
- Startup does not move the head; its pose is unknown until the first look.

A scan is one picture per angle (default 30, 0, -30), each taken after the head has settled, then the head returns. A stop
or a newer look ends the scan and leaves the head where that wants it.

## Checks

`tests/test_camera_head.py` and `tests/test_neck.py` cover this with a simulated head and camera. On the robot, once the
owner wants him to move: look 5 degrees up and back, and compare `looked.seen` with your own eyes. Then small angles to the
sides, and only then further.
