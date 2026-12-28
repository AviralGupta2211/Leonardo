# chase

A motion guide, not a finished film: a runner is chased by a car down a street and round a
corner, in three shots and 12.5 seconds of flat key colour. It is the second job in the
`cpp-film` skill, code as the storyboard. A reference-to-video model would follow this clip for
timing, framing and camera, and take the look from a reference picture and a prompt.

    make -C films film NAME=chase
    ./films/build/chase --list
    ./films/build/chase --mode guide --check

It was written by a fresh agent that was given only the skill, as a test of the skill. The agent
was stopped by a usage limit after the guide rendered and all 52 of its expectations passed, and
before it reviewed its own work, so nobody has judged the staging yet.

## Shot list (1920x804, 24 fps, 300 frames)

| # | Shot | Frames | Lens | Camera and action |
|---|---|---|---|---|
| 1 | 01-street | 0-95 | 24 mm | Wide, high angle. A crane travels up the street behind the runner, sinking from 5 m to 4 m. The runner sprints away; the car enters bottom left and goes after them. |
| 2 | 02-pursuit | 96-191 | 35 mm | Full shot at waist height. The camera leads the runner, tracking backward at 6.2 m/s. The car closes from 7.6 m to 4.4 m behind, frame left. |
| 3 | 03-corner | 192-299 | 24 mm | Wide, low, locked position, panning right 52 degrees. The runner swings wide round the corner; the car cuts inside and draws level as both go away right. |

## Colour key

| Colour | Stands for |
|---|---|
| Red body, skin-coloured head | The runner |
| Blue body, dark glass cabin, black wheels | The car |
| Green blocks with dark rectangles | Buildings and their windows |
| Dark grey with white dashes | The road and its centre line |
| Light grey | Pavements |
| Pale blue | Sky |

## Prompt to send with the guide

> Follow the reference clip exactly for timing, framing and camera movement. The red figure is a
> man in his thirties in a dark jacket, running hard. The blue shape is a dark saloon car. The
> green blocks are four-storey brick tenements, the dark grey is wet asphalt. Night, sodium
> street lamps, light rain, shallow haze. Photographed on a 35 mm film camera, handheld weight,
> natural motion blur.

Send one finished picture per shot with it. The prompt names nothing that is off screen.

## What is still wrong

- The runner uses the kit's procedural run cycle. In this project's tests a stiff figure in the
  guide gave a stiff person in the finished shot; recorded human movement did much better.
- The car has no suspension movement and brakes on a formula, not on a simulation.
- No reviewer has looked at the cuts. The checks say screen direction holds across both.
- The guide has never been given to a video model.
