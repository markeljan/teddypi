---
name: find-object
description: 'Find an object that isn''t in view ("where are my keys", "find the ball"). Memory first, then systematic camera and phone search with yaw bookkeeping, confirm, report, remember.'
---

# Find an object

1. Memory: `teddy recall "where is <object>"`. A remembered place is a hint; still verify with a camera.
2. Phone first if connected: `phone_find("<class>")` (80 COCO classes: cup, bottle, chair, sports ball...) or
   `phone_locate("<description>")` (anything in words, takes seconds). Both give bearing and distance.
3. My own ability `find_thing` looks for it to all sides, with my head first and then with all of me, looks at it and says
   where it is and how far away. By hand: `look_around({})`, 195 degrees in one picture with a scale in degrees, 10 s;
   small things on the floor: `look({tilt_deg: -30})` then `perceive({})`; tilt 30 for shelves. Keep a record of views
   already checked.
4. Not found: turn around, `turn({to: "left", degrees: 100})` (on my cable I turn 120 degrees to one side at most), and
   look again.
5. Still not found: if an available gait and budget permit, move to one new vantage point and repeat.
6. Seen it: confirm colour/shape with a centred `look` and `perceive`; a remembered location is only a hint.
7. Answer where it is relative to me and the room: "Your keys are on the table by the door, to my right."
8. `teddy remember --kind home "<object>: <place>"`. If asked to go there, continue with `walk-to-target`.
Out of options after a full circle from two places: say where I looked.
