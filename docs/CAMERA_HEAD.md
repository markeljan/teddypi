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

**At 0 his camera looks straight ahead** (`neck.CENTRE_US`). His head sits 14.5 degrees further down on its servo than the
maker meant it to, about a tooth: at the maker's middle, 1500 us, he looks at the floor before him, and there his head was
until 2026-12-29, when 0 still meant that. Angles in logs, recordings and notes from before are 16 higher than today's.

The middle of his lens is not the middle of the picture. So he sees from 20 degrees above the middle of his look to 32 below
it, 43 to the left and 33 to the right. What that shows him, by what his neck is told (his head goes nine tenths of that,
`neck.GOES`: told -45 it points to -40, and that is the angle that `neck.axes` and the tools that draw his pictures want):

| `tilt_deg` | the floor, from his toes on | who uses it |
|---|---|---|
| 30 | nothing nearer than 4 m; the face of somebody who stands 1.5 m away | in front of whoever talks to him (`Hub.look_up`) |
| 0 | from 55 cm | looking around and for people (`motion/around.py`, `LEVEL_DEG`); of somebody 1.5 m away up to the belt |
| -16 | from 30 cm | looking for a thing (`abilities/things.py`), and at the carpet to know where he stands |
| -32 | from 17 cm to 2.2 m | whether the way is free (`motion/way.py`) |
| -45 | from 8 cm to 0.9 m | right before his toes, as near as he can see (`motion/way.py`, `near`), for a thing that lies there (`abilities/things.py`, `LOW`, and the ball before he kicks it), and for whoever asks him to look at his feet |
| -51, -55 | from 10 and 12 cm to 0.6 m | nobody should: his own chest is before his eyes |

**His own body is in his pictures** when his head is lower than -43, and to his sides sooner: with his head 50 degrees aside his
chest and shoulder cover an eighth of what he sees at -32, and three quarters at -55. That is reckoned with the lab's model of him
(`tools/way_eval.py`, `begins`; its drawn pictures have his body in them since 1 January 2027, before that nobody had thought of
it). If his real lens sits 5 mm further ahead or back than in the model, the best angle is -53 or -42: no picture of the real one
has been looked at for that yet. He could see the floor right at his toes only if he leaned forward. A ball 11 cm before the middle
of his soles, where he kicks it, he sees a third of at -45 and nothing at -55.

His own lens and how the camera sits are in `data/camera_calibration.npz`, both measured on him on 2026-12-28 (the maker's
numbers made every angle 1.28 times too wide). Nobody has to know them: `motion/neck.py`'s `Lens` turns points of the picture
into directions as his head has them, and back, and `motion/around.py` (`sight`, `bearing`) into directions of the room.

With his head above 10 degrees there is no carpet in the picture, and the carpet is how he knows where he stands (docs/CORE.md).
So after steps, a turn or a fall, once his head has been still for 5 s and nobody needs it, he looks down to -16 for as long
as it takes him to recognize the place, a second or two and never more than 6, and up again. `goal_deg` stays what others
have asked for, and whoever wants him to look somewhere comes first. Sees he nothing there, he waits for his next step.

## The neck

The head servos have no sensor, and the pan servo ran to one side and stuck there until it broke (December 2026). So:

- Pan is on only with `TEDDYPI_PAN=1` in `/home/pi/teddypi/.env` (the owner's word, 2026-12-23: carefully, never hard to one
  side; the servo has not been replaced). Tilt works.
- A look is one timed turn within the limits: 15 ms a degree (the setting "neck speed") and 0.4 s at least, from one far side
  to the other too. He made that himself on 2026-12-28, because small steps stutter. Pan rests before a turn if needed. Where
  he tries how far his head goes, or whether a freed axis follows, he still goes in small steps. The camera compares a still
  view before the turn with fresh pictures after it settles. That his view holds still the pictures of the last second tell
  him, which the camera keeps for that, small and grey (`Camera.since`), so a head that rests begins to turn 40 ms after the
  wish instead of 180 (whole simulated Teddy, 2026-12-31).
- Aside and up or down he looks in one turn, as anybody does who looks at a face, where his head has gone before and he will
  know the place again: what he sees there has to share two fifths with a picture that he has kept. Then the camera says
  whether the head points there, and not where it would if one of the two servos, or both, had stayed behind. When it can't,
  he goes back and does one after the other, aside while his head is up, and so it comes out which of them it is; after two
  such looks in a row he does without for ten minutes. In painted rooms he looks at a face after 0.8 s instead of 1.8, in
  furnished ones after 1.0 instead of 1.4. In 1,400 looks he was never more than 5 degrees wrong about where, and 192 necks
  that got stuck were all noticed. While all of him sways by more than 6 degrees, in a walk, he keeps to one after the
  other, that is surer there.
- While he walks, waves or dances all of him sways: 5 degrees to each side and as much forward and back, once and twice a
  second. So he compares pictures from moments when he leaned the same way (`neck._swing`): before the turn with one from
  the last second, after it he waits up to a second for one. Near things pass by meanwhile, so the camera only says that the
  head went there, and how far the servo knows better (the camera was up to 12 degrees wrong about that, once in 70 looks).
  While he sways nothing locks his neck or ends its way; what is wrong with it the next look will find when he stands.
- How he leaned in a picture his sense of balance tells him, if he knows when it was taken: it comes later, by exposure and
  cable, and 30 ms of doubt about that were enough to spoil a fifth of his looks in a walk. He finds it out himself
  (`Neck.dates`, 31 December 2026): in a sway the horizon tips in his pictures, and he has felt that so much earlier. Near
  things that pass by seem to go to and fro as well, but they don't tip. 18 pairs of pictures tell him, six seconds of a walk
  in which nobody asks him to look anywhere. It stands in `neck.json` (`late`) and with every picture (`late_s`;
  `Frame.taken` is when the camera really looked), and after a minute he looks again, because light changes it. The whole
  simulated Teddy found 0.037 s where it was 0.04, and 0.119 to 0.122 where it was 0.12. Nobody knows the real one's yet.
  He needs his head up for that, a wave or a dance will do: when he looks at his way in a walk, the near floor moves past him
  too, and he keeps to what he believed.
- Measured in simulated walks that he feels as badly as the real one, with things beside him: 7 to 11 looks in 100 end
  without a yes from his camera, whether its pictures come 30 or 180 ms late, and most of them are there all the same. They
  begin after 0.3 s and take 2.2. When he reckoned with anything between 40 and 100 ms it was 41, after 0.8 s, and 3.7. When
  somebody pulls the picture a little on their phone: 8 instead of 42, and 1.4 s instead of 2.6.
- **His eyes stay on somebody while his feet turn him to them** (`Neck.along`, `Turning.turn_to`, 1 January 2027). Until then
  he saw somebody beside him, looked ahead again, and only then began to turn: that took 0.7 to 1.5 s, and he looked away from
  them for 2 to 4. Now his feet begin at once, he feels ten times a second how far they have brought him, and as far as that
  his head goes back. When he is broken off in the middle he still looks at them. So his camera can only say at the end
  whether his head has come along: it compares what he saw before the turn with what he sees now, where his head has to be by
  then, and where it would be if it had stopped on the way. Mostly it can say so at once. When it can't, a look 10 degrees
  aside and back can, each of them checked as ever, and what is wrong with his neck comes out there. When even that can't say,
  he looks at them all the same. If he wants to see his way in the end, he looks down as soon as he faces them and that is
  clear, still in the turn.
- Measured in drawn rooms, his sense of balance as coarse as the real one and his gears with their play: in 96 turns his eyes
  were 4 degrees off them on average, 86 were clear at once and 9 after the look aside, and he was wrong about his head by
  less than a degree. Down at his way he looked half a second after the turn, in one of ten after 1.5. Of 77 necks that got
  stuck in the turn 67 were locked and of 7 he said that he can't tell; 3 he took for fine, they lacked 7 degrees. Two corners
  of a room look alike: so what he sees has to fit within 1.5 degrees of height. With 3 it happened in 5 of 1,296 pairs of
  pictures that a neck stuck 27 to 74 degrees aside passed for a good one, with 1.5 in none of 1,548.
- As long as its pulse says further than something in its way lets it go, the end of the servo most likely, the servo pushes
  on against that. How far the head went does not tell it: it goes 0.9 degrees for each one that the servo is told, and where
  it turns back the gears swallow 1 to 2 (measured on 2026-12-28). But a head that hangs free follows a small step back at
  once (2.5 to 4 of 4 degrees), and one that is pressed against something does not (0 to 0.2). So he tries that step
  where a turn falls short, and the first time that he looks further to that side than he ever has (`clear` in `neck.json`).
  If the head does not follow by 1.2 degrees he goes on back until it does. Then he says how far it goes, and goes no further
  until he starts anew or somebody sets another limit. A turn that gets nowhere where the head has always gone locks that axis.
- After a wide turn the two pictures share only a strip. Where that is in each of them he finds roughly first, and then once
  more by its points alone (`turned(..., spots)`): within half a degree after nods of 40 and more, in two painted rooms. Without
  the second time it was up to 2, and that is 10 cm on the carpet. Where he finds it nowhere he looks last for the points where
  they have to be if his head went as it was told (`_there`).
- **His camera moves when his head turns** (1 January 2027): it sits 3 cm before the axes of his neck, so a nod of 30 degrees
  takes it 2 cm along. To far things that makes no difference, but the floor at his feet is 35 cm away. He took it for as far
  as the walls, so it looked as if his head had gone 1 to 2 degrees less far down than it had, he took what lay at his feet for
  1 to 2 cm nearer than it is, and over a plain carpet two pictures often did not fit at all. Now he knows for both of them where
  his camera was (`Spot`; the same numbers as in `teddyd/place.py`) and takes what he sees below the horizon for the floor.
  Tried in 6 drawn rooms with necks that go a little further or less far than he believes: 522 of 648 turns said how far his head
  had gone, none wrong by more than 2 degrees. Before, 179 of 324 did, and 5 of those were wrong by 3 degrees and more.
- Over a plain carpet he could not tell either whether the servo that nods still follows, and where he can't tell he believes
  that it does. Of 10 necks that hung, 5 were not noticed for as long as he stood there. Now he does not believe it where he
  sees the very same of the carpet as before, and nothing of what he should see by then: he tells the servo to go back, so that it
  pushes against nothing, and says that his camera can't confirm the look. He does not lock his neck for that, because dirt on
  the lens looks the same. A servo that goes to some other place, 30 degrees further than told, he still believes there.
- After a turn so wide that the pictures before and after it have nothing in common he knows the place by one of the last six
  pictures that he kept. Has he none from there since his body last turned, another view is enough: his head has turned, and
  he reckons that it went as far as it always goes. Where it does not look as it did, that same small step back tells.
  That some other turn would make the two pictures look alike proves nothing there: before plain walls one stretch of
  skirting board looks like the next, and he had taken 60 degrees to one side for 35 to the other and locked his neck, 5
  times in 90 looks in drawn rooms. Since 31 December he asks the whole pictures only where they share enough at the turn
  he was told to make: no false alarm in 96.
- From one side to the other two different views may look alike, such as the two corners of an almost empty room. In forty
  drawn rooms he took that 7 times in 720 looks for a servo that is stuck, and locked his neck (until 2027-01-01). Now the
  pictures on the way decide (`Neck._passed`): who has seen something else meanwhile has turned his head, one that hangs sees
  the same all the while. All 7 came out right, and he noticed all of 81 necks that really were stuck, 36 of them in dim
  light.
- A few points do not overrule all the rest of the picture. Along a skirting board they slide, and dirt on the lens and the
  pattern of the chip itself stay where they are when the head turns. So he asks the whole pictures whether the turn that he
  was told to make explains them better, and where both explain them as well, nobody can say. In front of a bare wall he had
  been up to 9 degrees wrong about where his head points, now it is half a degree.
- The whole pictures are compared in steps of three quarters of a degree: one degree beside the right turn a carpet no longer
  looks like itself. In quarters of the turn he had missed it, and when his head came up from the floor he took what he saw for
  another place, twice, and locked his neck: in drawn rooms at 11 places of 16, now at none. Perhaps that is how his
  sound neck came to be locked on the real carpet, too.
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
- Up it ends at 32 degrees. On 2026-12-29 he raised it step by step for the first time: free at 35, and at 40 something was in
  its way, which he felt and went back from. Nobody has looked yet what it is.
- Whether the lens data and the degrees of the neck are right, `tools/neck_lens.py` finds out from fifteen small looks at the
  room, and nothing has to be measured for it: for a new neck servo, another camera, or when camera and neck don't agree.
- Somebody who carries him, or stands up in front of him, changes the view like a servo that shoots off. That is probably
  how his sound tilt servo came to be locked on 2026-12-23. So he starts only while the view holds still. After a step that
  looks wrong the head goes back; when the old view does not return, a small step the other way shows whether the head
  still follows. If not, or if it shoots off twice, that axis is locked, also after a restart. He says so (`warn`). The second
  time he goes in turns of 20 degrees at most, which his camera can follow: after the same wide one he would only be mistaken
  once more. Where
  he sees too little to tell, a wall or a dark room, a look ends without a lock, and he does not turn his head aside at all.
- Somebody who sits right before him and talks with their hands fills his picture and goes to and fro in it, and his camera
  took that for a servo that shoots off or runs into something. In drawn rooms, with plain walls behind a visitor half a metre
  before him, 5 of 12 sound necks were locked within nine looks, with one a metre away 1 of 24 (until 2027-01-01). Now he
  leaves out of each picture what moves there by itself: where it differs from others of the last second that he took with his
  head like that (`holds_still`). When a step seems to have gone wrong he watches 0.2 s more for that, twice if need be, before
  he believes it. Where less than a seventh of the picture is left, whoever moves there has to say it: in a wide turn he sees
  them pass by, so his head has gone, and how far the servo knows better (`_says`). Of 60 necks none is locked now, 535 of 540
  looks end where they should, at most 3.3 degrees off, and in empty rooms they take as long as before. A servo that hangs he
  notices all the same while somebody sits a metre away, 30 of 30. At half a metre it is 11 of 15 within six looks, and mostly
  he says before that he can't tell. How much two pictures have in common counts as before, with whoever moves there: for a few
  hours it was less, and then he took one end of a wall for the other again. Of 252 looks 60 degrees aside 24 were 7 to 11
  degrees off, and a neck was locked. Now all 252 are right.
- Over a plain carpet he sees too little, too. Until 31 December his head stayed where it was then: before something in his way
  he had looked at the floor to his left, could not turn to the other side nor back, and walked on with his head at 53 degrees.
  In drawn rooms that was one look aside in four, with his head down at -32. Now he turns his head aside while it is up, and
  where the floor is not enough he looks up first, to 0, turns there, where he sees the room, and goes down again. That takes him
  1.5 s more. Going up or down does not count any more as work of the pan servo, after which that has to rest for 1.5 s.
- Over a plain carpet two things may stand out, one in each picture: he looked down from the end of a wall, a ball before his
  feet came into view, he took the one for the other, and his sound neck was locked. Since 2027-01-01 he reckons first what
  both pictures would share if his head has gone as it was told (`_bare`). Is that plain in both, they say nothing.
- Only his human takes a lock off, after looking at the neck, by telling him that it is free: `BodyClient.free_neck()`.
  He goes a step beyond the middle and back with every axis that was locked, and what still does not follow is locked
  again. While the camera sees nothing he leaves the lock on. Then `looked` has `freed`.
- `looked` on the bus tells how a look went, also one that was overruled.
- A nod or a shake of the head overrules no look: told to look up and to nod, he nods when he is up there. It is no wish to
  look elsewhere either, so what his head went down for is still over when that is over. Once he is stopped, no later look
  goes on with the one that was on its way. And when he nods or is stopped while he looks at the carpet by himself, his
  head comes up again after that; after a stop with a latch, when that is lifted (2026-12-31).
- Startup does not move the head; until the first look he takes it to be where the board has it.

A scan is one picture per angle (default 30, 0, -30), each taken after the head has settled, then the head returns. A stop
or a newer look ends the scan and leaves the head where that wants it.

## Checks

`tests/test_camera_head.py` and `tests/test_neck.py` cover this with a simulated head and camera. On the robot, once the
owner wants him to move: look 5 degrees up and back, and compare `looked.seen` with your own eyes. Then small angles to the
sides, and only then further.
