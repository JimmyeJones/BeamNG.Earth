# Changelog

What changed in each release of BeamNG.Earth, newest first.

## Unreleased

### Added
- **Autodrive** (your car drives itself to the GPS destination) can now also be started where people look for it. In the game's AI Control app, set the AI mode to **Manual**: with a GPS destination set, the car drives there. The app's own "Target: Map" list stays empty on this map: it lists the names of the road pieces loaded when the app opens, and never the GPS destination. The radial menu's "Other" ring has **Autodrive to the GPS destination** beside Nearest station, and there is a key for it under Options > Controls (none set at first). The map's Autodrive button works as before. A message names the destination, or says what is missing. Not tested in the game yet.
- BeamMP: players can travel together, as often as they like. In the chat, `/goto` with a player's name or a place goes there, `/bring` with a place asks everyone to come along, and `/bring` alone asks them to come to you; the world map's Players list and right-click menu have buttons for it. Each player is asked and stays put unless they say yes within 30 seconds. The server needs this version's plugin; a host can turn it off. Before, a player could be sent somewhere only once after joining. Not tested in the game yet.
- Driving toward a bridge that has not loaded yet, a plain grey temporary strip is laid over it from end to end, so the car can drive on instead of being braked or falling into the dip under the bridge. It goes once the real bridge is there and the car is off it. Where it cannot be laid (an end not loaded, a tunnel), the car is braked as before.

### Changed
- Raised medians and narrow traffic islands between two sides of a road look right: one smooth strip that fits the gap and ends in a rounded nose, at one height in the middle. Before, each side drew its own half or the island's edge lay over itself, which gave broken slabs at different heights, sharp wedges and sometimes half a median. Measured offline in four places, not yet seen in the game.
- The place where you start gets most of the processor while the game is still loading, so the first ground and roads are ready sooner.
- The world server gets more of the processor while you wait for it: a teleport on its way, the car held, or the car standing where ground or roads are still missing. It keeps that until they are there, with no time limit, and a quarter of the processor's cores (at least two) stays the game's alone. While you drive and the world falls behind, it borrows cores in steps and gives some back when the game's frame rate drops. Before, a teleport's extra cores were taken away after two minutes even if the place was not there, and a car standing at a missing bridge got none. "Borrow game cores when behind" off now also holds while the car is held. Tested offline only, not in the game yet.
- Autodrive hands the car back at once when you take over: brake, accelerate, pull the handbrake or steer with a key or a stick, and what you hold down counts right away. Turning a steering wheel alone does not end it, because the AI's steering moves a force feedback wheel too; press a pedal. It also ends, and says why, when you pick another AI mode, change, delete or leave the car (that car brakes to a stop), teleport, or leave the level. Before, the AI kept steering against you or started the car again. Not tested in the game yet.
- Autodrive waits at a bridge that has not loaded, also with "Slow down before bridges still loading" off. If the bridge does not come, Autodrive turns off and the car stays in front of it; before, it could drive on, or be set down past it. When it has to wait for a road to load, a message says so. In BeamMP it only ever drives your own car. Not tested in the game yet.
- After a teleport to a city never visited before, its first roads and its final ground should come sooner. The roads of neighbouring areas that a tunnel needs are now prepared by processes that were idle, instead of one after another at the end; a rail line in a place whose height data is still arriving is laid out once instead of up to six times; the place you left is no longer planned on beside the new one; and the one-time 74 MB gravity download waits until the first roads are there. The finished world should be the same as before. Measured offline at Norfolk, not yet tested in the game.
- In a small town never visited before, the elevation and land cover its first roads need are now fetched ahead side by side, a few at a time, instead of one after another as the planning comes to them. The same data is fetched. In test runs of the server at Chatham and Farmville, Virginia, planning the first area waited about 4 to 7 s less for downloads; how much sooner the first road appears could not be shown, the runs differed more than that among themselves. Not tested in game yet.
- The app's helper programs, which build the ground, the roads and the far view, now start while the game loads the BeamNG.Earth level instead of when it asks for the first place, so they should be ready when you arrive. They are the same ones as before, only earlier, and none start in the main menu or on other maps. On computers with less than 20 GB of memory the road helpers are replaced from time to time to keep memory low; the replacement now starts before the old one stops, unless memory is short. Not tested in the game yet.
- The list of map files of a newer map release is taken from the app when it comes with it, instead of asking the map provider for it with about 860 small requests in the first minutes of a new installation.
- Places with a large rail yard should load faster the first time: the tracks of a yard are built about ten times faster, with exactly the same result. The ground under a yard's tracks is now read all at once instead of a few points at a time for each track, and each track is compared only with what lies beside it instead of with every track in the yard. Offline at Norfolk's Lambert's Point coal yard two road tiles' tracks went from about 24 and 21 s of processor time to 2 s each; at Roanoke's Shaffers Crossing yard one tile went from 6.8 to 0.7 s. Not tested in game yet (earthfast 860).
- Footbridges over railway tracks now leave room for trains: a footbridge crossing a track rises to about 6.5 m over the track's ground (about 5.9 m over the rails), with ramps of 1 in 8, where it used to lie only 3-3.5 m over the ballast, or was left out completely where the map had the track and both ends of the bridge at the same level. Offline at downtown Roanoke (the walkways over the Norfolk Southern tracks by the Hotel Roanoke) the two decks that were 3.1-3.5 m over the track's ground now leave 6.5 m. To go back, set BNE_FOOT_RAIL_CLEAR=off. Not tested in game yet.
- Windows: when the launcher dies, the world server and its worker processes now stop within about 0.2 s and free the port. Before, the server stopped its process tree with taskkill, which took 6-10 s on a busy PC, and a new start could not use the port meanwhile. The server now puts itself and everything it starts in a Windows job that ends them all the moment the server exits, however it exits. taskkill is still used where the job cannot be made, or with BNE_KILL_JOB=off. A browser opened from the game's pages is started outside the job, so it stays open.
- On a desktop, the world server keeps about 1 GB less memory while driving fast, and the world ahead of the car keeps up better: once the whole server passes three quarters of its RAM limit, its biggest worker processes drop their caches between jobs (before, nothing was dropped until 90 %). On I-81 at 200 km/h with a 12 GB limit (3 runs each) the peak fell from 10.4 to 9.4 GB and the car waited at the edge of the loaded world 64 s instead of 113 s on average. BNGE_TREE=off turns it off.
- Driving fast, the ground and roads near the car should keep up better and the world server should use less memory: when the world falls behind the car, the server now lends the borrowed cores to the ground and roads near the car only, no longer to the distant land too (which started six extra distant-land processes, about 0.6 GB each, for the rest of the drive). In a test drive without the game (I-81 in Virginia at 200 km/h, Max RAM 12 GB) the server's peak memory went from about 12.6 GB to 10.1 GB and far fewer road tiles arrived after the car had passed; distant land may fill in more slowly while you drive fast. Not tested in a game yet.

- Driving fast, ground the game asked for and then gave up on (the car had already passed it) is no longer built: the next piece of ground no longer waits behind it. After a slow download this skipped up to 13 pieces in a row that would each have taken about 10 s. Not yet tested in the game.
- Docks and piers now stand over the water at marinas and along shores: before, their boats lay in rows beside nothing. They are solid, so you can drive onto the wider ones. Only docks that are on the map are built, and where the bank is high a dock can end in a step instead of a ramp.
- Mapped cell, radio and TV towers and masts are now drawn all over the world; before, most were missing. They all share one tower model, scaled to the mapped height where the map has one.
- Mapped helipads, such as those at hospitals, now have a concrete pad with an H and an outline. Before, there was only grass.
- Shops, restaurants, schools and churches whose parking lot is not on the map now get asphalt around them, and so do parking aisles, instead of grass, dirt or "sand". The shape is a guess from the building, the street and the land around it, so it will not match the real lot exactly, and a gravel lot may come out as asphalt.
- Small airfields look like airfields: taxiways and aprons are paved unless the map says they are not, and unnamed buildings beside an apron are drawn as hangars instead of houses.
- Grass and lawns are greener in humid climates (Virginia, Ohio, the Netherlands), where they used to look like pale sand. Dry regions, beaches and dunes keep their colours.
- Dead ends mapped with a turning circle now end in a paved cul-de-sac instead of just stopping. Mapped mini roundabouts are painted and mapped passing places are widened too. A dead end without a turning circle on the map still just stops.
- Houses in the countryside look more like houses: many were drawn as flat-roofed office blocks and now get a pitched roof, a porch and a front door facing the street. Small sheds have one storey, and mobile homes are drawn as such. Many restaurants, churches, hotels and shops the map does not label as such are now recognised from the business listed there.
- Houses set back from the road (up to about 90 m) now get a front door and a driveway; before, only houses close to the road did. A long driveway is left out where another building is in its way.
- When the ground ahead is late, the car now slows down smoothly before the edge of the loaded world and a message says why. In BeamMP, where the car used to stop dead from full speed, this is always on; in single player it is still the "Soft slow-down when the world is behind" setting, which now brakes much more firmly than before. If the ground stays away long enough, the car is still held at the edge.
- With a GPS route set, the ground along the route is now built ahead at normal speeds too, around turns, instead of only straight ahead. This happens only while nothing else is loading.
- First visits should load somewhat faster on PCs with 12 or more processor threads, because road work done by one process is now shared with the others. On Windows, the piece of ground the car needs next also goes ahead of the server's other work.
- Places you have visited before are planned once more after this update, so the first visit to each is slower once.

### Fixed
- A short piece of a divided road at a junction is as wide as its lanes: four lanes drawn 5.6 m wide ran into the pavement of the next piece (Washington Avenue, Washington).
- A motorway tunnel that goes on as another road no longer comes up to street level between the two where streets run over it (I-395 under Independence and Washington Avenues)
- A freeway leaves a tunnel level where the map ends the tunnel a few metres short of its face: it climbed to the street over it and fell 6 m into its cut (I-395 northbound, Washington).
- No building site's fence stands across a tunnel's covered lanes (I-395 under Washington).
- With AI in long tunnels on: one-lane ramps with shoulders are driven through their tunnels, and the road from a tunnel's open cut into its covered part is no longer cut in two (I-395, Washington).
- AI cars and Autodrive drive on through a tunnel mapped as two roads: the point where the two meet stood at the height of the street above, the car found no way on and stopped (I-395, Washington).
- A curved motorway ramp that ends in a street levels out before it: it kept its full bank to the end, a ledge of up to 0.7 m across the junction (Washington Avenue, Washington).
- A city tunnel next to one that runs under water no longer comes up into the streets over it where its mapped pieces join, and its box stays under them (I-395 under Constitution Avenue and 2nd Street, Washington).
- The GPS gets its route at once after a teleport near a tunnel; it could wait minutes behind the tunnel's own work, the autodrive standing still.
- No building site's fence, lamp or pole stands in the open lanes between a tunnel's covered stretches (I-395 in Washington).
- No small building stands in the lanes of a tunnel's open way in: one across I-395's in Washington stopped a car dead.
- An area loaded in the background keeps its own roads' lane counts, surfaces and sidewalks when the area beside it cannot be read yet: its roads were built up to a metre too narrow until then.
- One failed download of the roads' OpenStreetMap tags no longer takes the lane counts, surfaces and sidewalks of every other area for ten minutes: those already on disk are still used.
- The steel truss under a bridge no longer reaches down through the streets below it: posts of the Liberty Bridge in Pittsburgh stood in a lane by the Armstrong Tunnel.
- I-395's tunnel in Washington: the hill over the one tube no longer blocks half the other's lanes at its north end, and tunnel roofs no longer stick up through the street bridges that cross over them.
- The Harbor Tunnel in Baltimore: where one tube is in the open beside the other, still covered, its walls no longer stand in the other's lanes, the bank over the covered one no longer reaches into the open one's lane, and the railway above no longer lies as a ridge across the mouth.
- A bridge that ends just where the street below banks up to the road no longer ends lower than the road, a ledge across every lane.
- A bridge on a long road is as long as the map cell it stands in needs it: where its end stayed short over a slanted street, there was a hole in the outer lane (I-376 by the Squirrel Hill Tunnel in Pittsburgh).
- Fort Pitt Tunnel, Pittsburgh, inbound: the tunnel's concrete mouth no longer stands crooked in the lanes, and the bank of earth in the right lane in front of it is gone. A small service tunnel mapped from the middle of the motorway caused both.
- Autodrive no longer waits at a highway exit whose ramp comes back to the highway near the end of the loaded road network.
- A temporary bridge strip keeps the bridge's slope past its end; before, it went on level, then dived, and a fast car took off there and landed hard.
- The deck guard sees a covered road's missing floor in time on a straight freeway too, and a car waiting in a tunnel or under a crossing street is never put onto that street.
- Autodrive, made to wait at speed just after the road network was renewed, brakes along its path; before, it braked with the wheel straight and could leave its lane in a bend or before a fork.
- Where a two-way road splits into a divided one, its double centre line runs on and opens round the median; before, the road had no centre line for some 20 m there (Old Franklin Turnpike in Rocky Mount).
- Where a ramp leaves a road that goes on with as many lanes, the road's edge, its lines and the raised median beside it change width smoothly; before, the curb jumped by up to a metre (Old Franklin Turnpike in Rocky Mount).
- Autodrive drives on through short covered stretches of a road mapped as a tunnel (an underpass, a street bridge over a motorway in a cut) instead of stopping before them for good (Atlanta, I-75).
- No temporary bridge strip is laid for a bridge that the planned route passes by: its ramp could stand across the lanes (Atlanta, I-75/85).
- Where a ramp's tunnel merges into a motorway's tunnel, no ridge of ground stands along the lanes between them and no wall of soil across them at the mouth (Atlanta, I-75; Pittsburgh, Crosstown Boulevard).
- Bridge columns no longer stand in the lanes of a road that the map calls a tunnel but that lies open or only just under the ground (Atlanta, I-75).
- The temporary strip over a bridge that has not loaded yet no longer damages the car: it reaches the ground when new ground arrives while the car is on it, has no raised front edge, and where two bridges part the strip of the other one stays below the one being driven on.
- Autodrive no longer circles at walking pace into a kerb when the roads reload in the middle of a turn: it took the junction already behind the car as its next point.
- Autodrive waiting for the next road no longer sinks and jumps back up by several metres while the ground ahead is swapped in: it waits up to 4 seconds for the finished ground.
- A car waiting at a tunnel's entrance is no longer thrown several metres into the air when the ground around it loads (I-75 in Atlanta).
- A ramp leaving a climbing bridge no longer stands up to 18 cm out of it at one corner when the ramp is the wider of the two: cars turning onto it hit the edge (West Adams Street over the Kennedy Expressway, Chicago).
- Bridge columns no longer stand in the lanes of a wide road under them: they keep off by the road's real width (Atlanta's Downtown Connector, Chicago's Eisenhower Expressway).
- Flyovers built after the height survey was flown, and the ramps that lead to them, no longer sink into the road they cross or start on the ground beside it (Chicago's Jane Byrne interchange).
- Corners where a street with sidewalks meets a road without them are rounded too, and the sidewalk ends before the corner; its square curb stood in the way of a right turn.
- Traffic signal poles stand 0.6 m farther from the curb, so a car turning right into a narrow street does not clip them.
- Ramps leaving side by side from a bridge the lidar measured each start at their own height again; they were all brought to one height, which left walls of half a metre beside the freeway (Downtown Connector, Atlanta).
- Short, steep bridge ramps no longer hit the street at the bottom with a hard edge: they level out on a curve first (seen on a ramp off I-290 in Chicago).
- Freeway bridges raised to meet a ramp beside them rise and fall gently instead of humping, and a ramp's bridge ends level with the road it continues as, such as on the Downtown Connector in Atlanta.
- Freeway connectors with three or more lanes have normal lane widths, so a ramp's bridge beside them no longer stands in their left lane, such as on the Kennedy Expressway in Chicago.
- Freeways no longer dip where the ground data has a hole just before a bridge, such as the 2 m dip on the Downtown Connector in Atlanta.
- An exit lane that crosses a bridge beside its freeway is no longer lifted out of the freeway's lanes with a step at the bridge's end, and short freeway bridges near the coast rise and fall gently, such as on I-695 over North Point Boulevard near Baltimore.
- First visits to dense city centers do less work twice: roads around freeways whose lane count changes are kept once read, instead of being made again by every process and on every visit, and a large tunnel network is worked out by one process and read by the others.
- A street on a slope no longer has a dip and a hump where freeway ramps cross it at an interchange, such as Cove Road over I-695 near Baltimore.
- A freeway now goes into a bridge's climb on a gentle curve where there is room for it, instead of a sharp bend at the bridge's end that could damage a fast car, such as on I-695 near Baltimore.
- In dense US cities the roads ahead are planned faster again: a road's official lane and speed records are looked up near it only, instead of among all of its area's, with exactly the same result.
- After a teleport, or when the starting place changes right away, work stopped halfway no longer leaves incomplete roads in the server's memory, which made it plan the same areas a second time.
- The first visit to a dense city is planned faster. One area's road plan reads the roads of over a hundred areas round it, and the buildings and structures read in between pushed them out of memory, so each was read and its roads were made again 5 to 9 times (by the White House one plan took about 115 s instead of 234 s on the same PC, with the same memory).
- On a first visit the heights round a cell's tunnel roads are fetched side by side, not one after another: near Natural
  Bridge the plan of the first roads stood 80 s on them.
- On a slow or busy PC, a road plan that takes more than 4 minutes is no longer started again by every process that waits for it, which made it slower still: one of them tries it a second time, the others wait for whichever is ready first.
- The ground over a road tunnel under an airport is whole again. Where levelling the runways took the ground down below the tunnel's roof, a strip was cut open along the whole tunnel, and a car could fall out of the world on the taxiway (Airport Road at Roanoke-Blacksburg Regional Airport, Virginia: 280 m). The tunnel there is now a lower arch that fits under the runway.
- Motorway bridges whose laser heights are not in yet no longer climb steeply at their ends to clear a street or siding right beside the abutment (I-581 in Roanoke rose 4 m and fell again at 6 % at both ends, and damaged cars at 70 mph).
- A main road keeps its slope where freeway ramps join or leave it at a shallow angle (US-11 at Natural Bridge dropped away and then ran flat for 9 m at such a point, and damaged a car at 69 mph).
- No more bump where a bridge ends just before an exit (I-581 in Roanoke threw a car up there): the bridge's end and the few metres of road behind it now keep the road's own height instead of the slope beside the bridge.
- Driving on a first visit: the next piece of ground arrives up to 4 s sooner. It no longer waits for a detailed photo that keeps coming too late anyway; it shows the preview photo and swaps in the detailed one when it is ready, as it already did after the wait.
- Where the two directions of a motorway cross bridges side by side, the inner lanes no longer run into the guard rail between them, and the autodrive stays clear of it (I-581 in Roanoke). Where a motorway gets wider or narrower, its shoulders change width and its lanes stay as they are.
- Two tunnels close beside each other: the outside wall of one no longer stands at the edge of the other's lane near the entrances.
- Faster first visits in cities: planning the turn lanes at intersections takes about a quarter of the processor time it did (same roads as before).
- Two tunnels close beside each other no longer have a piece of the one's front wall standing in the other (Airport Road at Roanoke, where cars drove into it).
- The autodrive no longer slows down from 90 to 55 mph every 2 km on a motorway: its AI saw the road end as near as 150 m ahead and braked for it. On fast roads it now sees 650 m further.
- Twin bridges side by side stay at one height at their ends: easing one twin's end alone set it up to 39 cm off the other (I-581 in Roanoke).
- Where one bridge ends on the side of another that climbs, there is no kerb across the climbing road any more. The joining bridge's level end stood up to 19 cm above the lane (Walnut Avenue at Old Woods Avenue, Roanoke, Virginia) until measured heights arrived; it now lies in the other road's surface and eases back to its own height over 12 m. The same with sidewalks on the joining bridge, whose kerb stood 28 cm high there; they stop at the road they come to.
- A divided road whose two halves lie less than 0.8 m apart no longer gets a sidewalk between them. Each half's inner sidewalk reached about 2 m into the other half's lane, and cars drove into its end (Orange Avenue at Williamson Road, Roanoke).
- A street that leads onto a bridge just past a junction no longer drops steeply to the junction and bends up again behind it: the ramp and side roads meeting it there are held at the street's own height, not at one read down in the cut under the bridge (Broening Highway at I-695, Baltimore).
- On a first visit, a piece of road or a bridge could be missing for up to four minutes, because one of the app's processes waited for another that had already stopped working on that place. It happened when you went to another place while roads were still being planned. The log now also says what a process is doing when others wait long for it.
- The ground no longer jumps under a moving car on a first visit when the next piece of ground is late: a rough stand-in was put under the car although it still stood on finished ground, and could throw it up and damage it. The car now keeps the finished ground as long as there is enough of it ahead. At very high speed it can still happen, but less often.
- A bridge that climbs to its height over water no longer has a hump at the shore: it rose up to about 1.5 m too high there and dropped back again, a hard bounce at 70 mph (I-695 at the Key Bridge). It now rounds off smoothly, and near the shore it stands a little lower over the water. It also stays level over a small island in the water, where it used to dip.
- No more knock where a road goes onto a bridge whose heights are not measured: the bridge now begins at the slope the road arrives with and bends gently to its own (the approaches of I-695 at the Key Bridge, I-581 in Roanoke).
- A road no longer ends above or below the bridge it leads to when the measured heights of a place arrive while you are already driving there. The ground and the bridge could be built from different heights, a step of 1.6 m hit at motorway speed (I-64 in Hampton Roads). A place now keeps the heights it started with until the server is started again; the measured ones are prepared meanwhile and used from the next start.
- On a first visit, the road up to a bridge could already be at its exact height while the bridge itself was still about 2 m too high, and the car drove in under it. Such a bridge is now built again at once, kept ready until the road under it arrives, and shown together with it even while you drive up to it.
- A bridge that is built again while you drive up to it (its exact heights arrived, say) stays solid the whole time: the old deck is taken away only in the moment the new one can carry the car. Before, a car could fall through a bridge it could see.
- The loading line stays until the ground under the car is the finished one with its picture; it could go away while a road was still plain sand.
- A car or plane that breaks through a lake bed far from any road it drove on is put back too, instead of falling for good.
- No guardrail stands down the middle of a one-way road any more, and no guessed highway lamp stands in the narrow strip between two carriageways that run side by side (I-64 at Willoughby Spit: hit at about 85 mph).
- The car stops before the mouth of a tunnel that has not loaded yet, as it does before a bridge, and the tunnel is built first. It hung over the open ground there before.
- It also stops where the tunnel is there but the quick first ground still stands across its mouth. A car hit that wall of ground at 68 mph at Hampton Roads.
- After a jump, a car that the houses or walls loaded into is set on the nearest road even when the place took minutes to load, not only within 90 seconds.
- Autodrive no longer leaves a motorway for a service road that crosses over its tunnel (the I-64 Hampton Roads tunnel), and it goes back to its route when it has ended up on another road beside it.
- A wall of ground no longer stands across the road at a tunnel's entrance when its ground was being made while something more urgent came up (the I-64 Hampton Roads tunnel).
- Bridges over wide rivers in the US no longer stand far too high until their survey is in (I-64 in Hampton, Virginia: 31 m instead of 12 m), and a bridge no longer has a step across all lanes where one piece of it was made before its survey arrived and the next one after: each new piece starts where the one beside it ends.
- Resetting your car could throw it back many kilometres, to a place you had left long ago. The place it goes back to now follows you once you are more than about 700 m from it.
- About every 15 km the game moves its origin to the car. At that moment the road just ahead and all the trees round you could vanish for several seconds, at speed on a road loaded only just before. Roads now stay, and trees stay until their new copies stand.
- The world server no longer keeps planning roads in the background after everybody has left the game.
- Every reset of your own car is now written to the log, with whether the game's reset/recover action asked for it.
- A car that falls out of the world (a tunnel floor, a lake bottom or a piece of ground that is not there) is set back on the last solid place it drove over.
- Bridges still loading: a car held over the end of one is set back on the road before it instead of being let go in the air; it waits up to two minutes instead of 45 s; a gap found late is braked for harder before the car is stopped at once; in BeamMP the car gets its speed back when the bridge comes.
- A car held in the air after a jump ("waiting for collision to load") no longer hangs there for good when no ground is found under it, and the map lets you go somewhere else meanwhile.
- When a place you teleported to takes long to load, the map's Go works again after 30 s instead of two minutes.
- The game no longer stops for about half a second (at worst almost 4 seconds) roughly once a minute: the mod asked Windows about the graphics cards for its performance log, and the game waited for the answer. In BeamMP sessions the mod also no longer writes a status file every 5 seconds, a step in which the game sometimes stopped for up to 4 seconds.
- Places you had already visited were built again from nothing each time while the US road inventory (lane counts, geo.dot.gov) was out: no ground, road plan or road tile made in the US was kept. They are kept now; lane counts the outage left out come at the next start after the service is back.
- After a teleport to a place never visited before, the first rough ground no longer waits for the neighbouring areas' map and elevation data. One such piece took almost 18 minutes in a play session, and the jumps after it waited behind it.
- Pressing Go twice, or teleporting within the same area, no longer has the ground and roads around you refused for up to two minutes.
- A ramp or one-way carriageway that begins beside the end of a two-way road no longer presses a flat step into that road (VA 40 by Rocky Mount: 5 %, flat, then 8 % at the junction; now a steady climb).
- A car held in place while the ground under it loads is no longer bent by the hold (a parked second car, or your own in multiplayer, picked up damage while standing still).
- In deserts, the ground on top of underpass portals and behind retaining walls is sand, no longer a strip of green grass.
- While the US lane-count service is down, new places load faster: every ten minutes all of the server's processes asked it again and the roads waited for them, 20 seconds or more. Now one asks in the background, and the roads go on without it until it answers.
- Autodrive and the GPS no longer stop working for up to 40 seconds after a teleport to a far place: they looked up the last place's roads in the emptied road map, an error every second until the new roads came.
- Autodrive should no longer stop in the middle of a road it is driving for the first time, waiting for the road network ahead. While height or lane data was still missing, preparing that network took 20-25 s for each stretch, and on US 220 in Virginia at 130 mph the car stood for over two and a half minutes. It now takes about 0.3-2 s for most stretches in tests outside the game (about 8 s for the first one in a new place), and near the end of the known roads it goes ahead of other road work. The GPS arrows and the minimap use the same network. Not yet tested in the game.
- The game's AI Control app keeps what you set there while Autodrive drives: Risk, Route Speed and its Mode, In Lane and Awareness. Every few hundred metres, whenever the car was given its route again, they went back to risk 0.3 and the legal speed. A speed typed without a mode now counts as a top speed. The car still brakes for the destination.
- Autodrive says so when it cannot start because the car faces against the traffic, and "driving to" has a name again for a plain point on the map. What Autodrive tells you is also written to the game's log now.
- A car you left parked no longer falls through the ground when you (or, in BeamMP, the player you are watching) drive about 500 m away from it.
- Reflecting pools and named ornamental lakes hold water: the lake and pools by the Burj Khalifa and the Lincoln Memorial's pool were dry ground.
- Landmarks shown as a 3D model from 3dmr.eu keep their own colours in BeamMP and after an update. The Burj Khalifa was drawn bright orange.
- Bridges the map draws shorter than their river: the road no longer dives down the bank to a deck metres too low (VA 122: 15-18 % and a fold at the deck, now under 5 %).
- Very fast aircraft: the map's origin follows them again.
- Yard fences stand on the ground and follow its slope, have a post at each end and leave no stray single piece.
- Power poles and street lamps along roads without sidewalks stand on the ground (they floated up to 6 m over dips).
- Cul-de-sacs follow their road's slope and driveways meet them at the edge (they were a level disc the road sloped down into, with ridges across).
- Parking lots are smoother: guessed filler roads across the stalls are gone (they cut ledges into the lot).
- Slate roofs have slates of a real size (each was 0.75 x 1.2 m).
- Roundabouts mapped in pieces are one even ring (parts of a single-lane one were 10 m wide, others 5.7 m), and small US ones have no trees inside.
- A main road no longer jogs sideways where the map has a driveway's end a little beside its line (VA 40 in Rocky Mount).
- Autodrive: at high speed the car no longer stops for up to a minute before the end of the loaded road while the next
  piece of ground is ready.
- US: a state data service that is down no longer leaves roads with too few lanes for good.
- A tunnel under a street junction stays under it. Its road came up to street level through the junction where the streets above happened to meet right over the tunnel (next to the Burj Khalifa in Dubai).
- US: main roads get their real number of lanes, and their speed limit, from the government's road inventory where the map does not say. Many four-lane streets were drawn with two.
- Schools, libraries, hospitals and other public buildings with one or two storeys and a flat roof are no longer drawn as windowless stores with adverts.
- A shopping strip or office block where a congregation rents a unit is no longer drawn as a church with a steeple.
- A house next to a cell tower is no longer drawn as a tall windowless block (US: its height was measured on the tower).
- Radio telescopes are drawn as dishes of their mapped size, all over the world, single ones and arrays such as the Very Large Array. The Green Bank Telescope was a round glass office tower.
- About every 15 km the world moves its origin to you. Coarse far ground kept through that move no longer hangs over roads that lie in a cut.
- In BeamMP, a car stopped because the ground ahead was not there yet drives on at the speed it had once the ground comes, as in single player, unless you are braking. It used to start again from 0 mph: a wait of 0.3 seconds could cost all of 149 mph. The stop also comes later, so ground that is only a moment late no longer causes one.
- Roads that were first built before their detailed height data arrived are now completed in the same session where the ground under them stays the same; the others are completed after you have been away. The world server no longer builds such roads again and again. Not tested in the game yet.
- When a worker process of the world server dies just after a teleport, the finished ground with levelled roads is built again (up to three times). Before, the rough first ground could stay around the start for the rest of the session. Not tested in the game yet.
- The world server no longer loses a worker process when one job takes longer than four minutes, as on a slow first visit on a busy PC. The note it writes about such a slow job could itself crash the process, and its work had to begin again. A rarer crash caused by Python's own question to Windows about the PC is avoided too.
- A double click on BeamNG.Earth's tile in the main menu loads the level once. The second click could load it a second time, right after the first load had finished. Not tested in the game yet.
- World map with a controller: while the box "Pre-cache along this route?" is open, X starts the download, as its button says. Before, X teleported you to the destination, A cleared the GPS route and Y started Autodrive. A and Y no longer act behind the box for a picked area either. Not tested in the game yet.
- The settings page's "Download page" button for a new version opens the page. It used the game's own way to open a link, which refuses GitHub. Not tested in the game yet.
- Settings page: pressing "Restart world server" twice no longer leaves "a restart is under way" on the page after the restart has worked, and pressing "Change..." twice opens one window. Not tested in the game yet.
- Add-ons page: when the BeamNG.Earth app closes or restarts while an add-on is being installed, started or stopped, the page says so and its buttons work again. Before, they could stay off until the game was started again. Not tested in the game yet.
- After a level restart, trees near the start could be missing until you drove away and came back, when they were being built at the moment of the restart. Not tested in the game yet.
- The 3D map shows its height in metres and kilometres when the game is set to metric units, and more of its messages, and those of the settings page, are in your language. Long destination names on both maps are shortened with "..." instead of squeezing the buttons beside them. Not tested in the game yet.
- The altitude app goes on after the game's Lua was reloaded; it could stand still until it was opened again. Not tested in the game yet.
- Without internet, distant ground near an airport now appears in full detail even when the height data around the runway was never downloaded: only the smoothing of the ground round that runway is left out until the data is there. The first visit could leave that data out when the list of runways arrived too late. Not tested in the game yet.
- A piece of distant ground that cannot be built (for example without internet, when a part of its data was never downloaded) is tried again after 2 seconds, then after longer and longer pauses, instead of again and again without a pause; and it is now tried again even when you stand still. Not tested in the game yet.
- One failed request while BeamNG.Earth starts can no longer leave part of it on last week's map data while the rest uses this week's: the whole session now uses one version. Not tested in the game yet.
- Playing without internet: places you have visited keep their roads, buildings and other map data. The data was on your disk, but without a connection BeamNG.Earth could not tell which version it was and left it out whenever something had to be built again (for example after an update). Not tested in the game yet.
- When the game uses another BeamNG user folder and BeamNG.Earth could not save that folder for its next start, it now says so instead of telling you that a restart is enough (not yet tested in the game).
- Starting BeamNG.Earth while an earlier world server is still busy on an overloaded PC no longer calls that server "stuck" after 8 seconds: it waits up to about 30 seconds as long as that server is working, and then says that it is still running (not yet tested in the game).
- Going back to the BeamNG.Earth map after another map or the main menu, in the same game session, now looks like the first visit again: cliff rocks and cliff faces have their materials, the ground texture has the right size on the Low and Medium presets, and in winter the snow look and the thinner grass are there. Not tested in the game yet.
- Leaving the map while it was still loading no longer carries things over: roads, buildings and wind turbines of the place you left are not kept for your next visit, and a wet or icy road from there cannot change the grip on another map. Not tested in the game yet.
- Teleporting again while a teleport is still loading: the first place's finished ground can no longer push out the second place's, which left ground sticking through the roads there. Not tested in the game yet.
- If the world server restarted while the 3D map looked at a far place, the map could no longer be closed and the car stayed frozen. It should now load the place again and close as usual. Not tested in the game yet.
- Looking at a rainy or snowy place in the 3D map no longer changes the road your car stands on. Before, the car's dry road could still be wet for up to about 45 minutes after you closed the map (or a wet one dry), and in BeamMP its grip could be that of the place on the map. Not tested in the game yet.
- The clock's time zone is your car's again as soon as the 3D map closes, instead of with the next weather update. Not tested in the game yet.
- The car's own navigation screen now points the right way too while the 3D map looks at a far place. Not tested in the game yet.
- Leaving an icy place for another map and coming back: AI cars drive carefully on ice again on the second visit. Not tested in the game yet.
- On long drives the game's memory use no longer grows with every direction sign passed: the pictures of signs left behind are now removed after about a minute. Before, all of them stayed loaded until the game was closed. Not tested in the game yet.
- With a GPS route set, looking around in the 3D map far from the car no longer changes the route. Before, looking at the destination could count as arriving there and clear the route, looking at a waypoint could count as passing it, the route could be planned again from the place on the screen, and Autodrive turned off with "the car was moved". Not tested in the game yet.
- Autodrive should no longer turn off with "you are driving" after the car is reset (by you, or by Autodrive when it is stuck), or when the car pulls its own parking brake: after a crash, on low air pressure in trucks and buses, or with the engine off in the dump truck and the wheel loader. Not tested in the game yet.
- The P key (parking brake on/off), and Space while the car stands still, now take over from Autodrive as Space does while driving. Before, Autodrive did not notice them. Not tested in the game yet.
- In BeamMP, looking at a far place in the 3D map should no longer make your car jump there or disappear for the other players, nor misplace their cars for you. With the host's real weather, everyone also no longer gets the weather of the place the host looks at. Not tested in the game yet.
- While the 3D map looks at a far place, these now use your car's place instead of the map's: "Nearest" and the low fuel prompt, "Save this place", the map's "to my car" button, cars left behind far away, the car's own navigation screen, and add-ons that ask where the car is. "Nearest station from here" in the map still searches round the place you clicked. Not tested in the game yet.
- Time spent in a paused game no longer counts as Autodrive waiting for a road, so "Autodrive waits" does not appear just because the game was paused. Not tested in the game yet.
- First visits: the processes that draw the distant land use the same prepared roads as the ones that build the ground near the car again. In the development version they prepared every road area a second time, for slightly different road widths, which cost processor time and could leave the distant ground at a road a little off from the ground beside it. Not tested in the game yet.
- A viaduct no longer shoots up and down where one short part of it has a wrong survey height: the decks beside that part now keep their own heights instead of being pulled to it (Houston, the busway viaduct: up to 27 m and back within about 50 m, with a 1 m wall across all lanes). Measured offline, not yet tested in the game. BNE_OBS_STEEP_JOINT=off turns it off.
- Rebuilt interchanges: a ramp newer than the height survey no longer lies on the streets it crosses or in a trench under the ground beside it. The survey had read the street from before the ramp was built; such a ramp now takes the height worked out from the map (Houston's I-610 / I-69: walls and slabs on the lanes of four ramps and the roads under them). Road plans are made again once. Measured offline, not yet tested in the game. BNE_OBS_ROAD=off turns it off.
- AI cars and Autodrive should no longer run onto the curb where a road goes on narrower after a junction, for example from four lanes to two on Williamson Road in Roanoke. They now move in before the junction instead of in the middle of it. Not tested in the game yet.
- Chesapeake Bay Bridge-Tunnel: the road goes down into its two tunnels at about 4 to 4.6 %, where it was up to 8 % right after the portals. The real tunnels are published as 4 % at most. The road now lies about 3 m under the sea at the portals (an estimate, as the islands' height is: neither was measured), and comes down to there at 4 % from the island's top. The service road beside and over the Thimble Shoal Tunnel's south portal stays on top of the island, instead of sinking into the way in. The buildings over the four portals stand 6.5 to 7.5 m over the road; three of them hung 2.3 to 4.2 m over it. The Monitor-Merrimac tunnel's south portal, on an island that was not measured either, gets the same: 5 % instead of 8 %, and a 0.4 m edge in one tube and two 1.3 m rises in the service road over it are gone. The ways in lie below the sea and are kept dry out to the road's edges. At the Chesapeake Channel Tunnel's entrances the ground no longer has a hole beside the wall where a wheel could drop in. Measured offline only, not tested in the game yet.
- Undersea tunnels: from more than a kilometre away and from the air, the sea no longer covers the road's way down into a tunnel on an island. At the Monitor-Merrimac tunnel's north end a 6.6 m wall no longer stands in the outer lane: its two bores, whose mouths are 2 m apart, now share one portal. Measured offline only, not tested in the game yet.
- Windows: a damaged saved file for the distant pictures' colours is now deleted and made again. Before, it could not be removed, so the distant ground over it failed or was worked out again on every visit.
- After a power cut or on a full disk, a saved file could be left empty, cut short or full of zeros, and the place it belonged to then failed at every visit, or stayed without its snow, parks, measured roofs, rail tags or road heights. Such files are now noticed, deleted and made or downloaded again, and the rest of the world loads as usual.
- Two world servers starting for the first time at once could leave the gravity tables incomplete until a later start; they are now kept whole.
- With BeamMP installed but no session joined, the mod took your own car for another player's. The slow-down before a bridge that is not loaded yet did nothing then; it should now work as it does without BeamMP. (Not yet tested in the game.)
- Sidewalks now go on around a roundabout: where a street's sidewalk reaches one in a town, it continues along the ring to the next entry and joins the sidewalk there. Before, it ended a few metres short and only a narrow curb went on. Where two entries lie very close together a gap can remain, and European towns keep the narrow curb. Not tested in the game yet.
- Runway centrelines at small airfields are in the middle of the asphalt again. Where the map also has the runway, a few metres beside the position in the airport data, the asphalt was widened on one side only (up to 3.5 m at Smith Mountain Lake Airport). Not tested in the game yet.
- Picnic pavilions in parks in the US and Canada are now open roofs on posts that you can drive under. Before, they were closed houses with windows, some three storeys tall. Bus shelters and carports whose only height is a guess from an aerial photo no longer end up as tall as the tree above them. A shelter the map does not label as one is still drawn as a small shed. Not tested in the game yet.
- BeamMP: a car held before a bridge that is not loaded yet should no longer lose its gravity while it stands on solid ground. (Not yet tested in the game.)
- Houses on slopes no longer stand too tall over a blank wall. Where the ground falls more than about 1 m under a house, its height now counts from the ground it was measured from; the lower storey shows windows on the downhill side, and front doors and porches there reach the ground or get steps. Houses on flat ground are unchanged. Not yet tested in the game.
- Fast two-lane country roads in the Americas that the map calls "unclassified" now have their yellow centre line, like the road they continue. Not yet tested in the game.
- A teleport onto a bridge now puts the car on the bridge. Until the bridge was loaded, the car was set on the ground or the water under it, and it stayed there (for example on the Chesapeake Bay Bridge-Tunnel). Now it moves up onto the deck, into a lane, as soon as the bridge is solid; a message says so if the bridge does not load. Not yet tested in the game.
- BeamMP: while you watch another player's car, the mod no longer stops, slows down, moves or sets back that car on your screen. A teleport moves your own car. Not yet tested in the game.
- A car that the mod holds until its ground has loaded is let go when you change or delete the car, or leave the level. The game no longer stays paused, and in BeamMP the car no longer stays without gravity or falls out of the hold when the weather changes. Not yet tested in the game.
- On a very busy PC, a search or a map layer whose question could not be sent no longer waits forever: the search and "Nearest station" say that there was no answer, and the station and power plant icons are asked for again. Not yet tested in the game.
- Saved areas: adding or removing an area while its size is being counted no longer leaves a wrong total, or a wrong "enough room" answer, for up to 10 minutes. Not yet tested in the game.
- The world server's processes let go of more memory when it runs short: finished road plans, which are read back from the disk cache when needed, and map data that the last log message had kept in memory. In a test in central Richmond, a road process kept 430 MB instead of 611 MB after making nine tiles. Not yet tested in the game.
- Loading a new city: when the server replaces a worker process to save memory, the road plans that process is still making are now finished before it ends. Before, they failed ("cannot schedule new futures after shutdown" in the server's log) and the roads waiting for them began again. Not yet tested in the game.
- Slow internet: a worker process waiting for a download, its own or another process's, is no longer taken for a hung one and restarted after five minutes. One that really hangs still is, and it alone: before, one stuck road tile restarted all the road processes, which lost what they had loaded. Not yet tested in the game.
- Driving fast, the ground ahead should less often arrive brown, without a picture: the quick picture shown until the real photo is ready is now started before its piece of ground is built, and it no longer waits behind other pieces of ground or full photos. Not yet tested in the game.
- Several causes of the world server not answering the game for 2-11 s at a time on a busy PC are gone; waits of up to 1-2 s can still happen while the PC is overloaded. It waited for new helper threads to get a processor, for a lock another thread held while it read files, and for helper programs to start at the first place. Not yet tested in the game.
- With winter on, fewer and shorter freezes in the minutes after a teleport with a new game version or a cleared cache: the game makes a far picture of every tree shape the first time it sees it and stands still for 0.3-3.5 s for each. Autumn colours now come in two strengths instead of four, distant clumps of trees in one, and while driving a colour strength that already has its far picture is used. The game still makes each remaining picture once. Not yet tested in the game.
- Dense places with tunnels are planned much faster while their map or measured heights are still being downloaded: the widths of a whole map square's roads, and the ground at tunnel entrances, were worked out again for every piece of railway and every tunnel in it. Planning the ground around Boston's Fort Point Channel from nothing had not finished after 50 minutes on a busy PC; it now takes 13.
- Some underwater tunnels that were left out should now be built. The Midtown Tunnel's westbound bore between Norfolk and Portsmouth (US 58, opened in 2016) was missing, and the road ended at the river bank: the elevation there is older than the tunnel, so no floor could leave its entrance at a normal grade. One bore of London's Silvertown Tunnel was missing for the same reason. Such a tunnel now starts on a low fill at its entrance, and is a closed box wherever it lies under water. One tunnel that cannot be built should no longer take the ones beside it with it, as in downtown Boston (I-93 and I-90 under Fort Point Channel). BNE_SUBSEA_LAST=off turns it off. Measured offline, not yet tested in the game.
- On a very busy PC the game no longer loses its world server for good. When the server could not keep up for several minutes, the game's position reports piled up until the game closed the connection ("outgoing queue limit exceeded"), and every place after that said "not connected". Now only the newest position waits, and the server skips positions that are already out of date and keeps answering while it catches up. If the connection does drop, the game gives a slow server longer to answer (up to 30 s instead of 4), connects again by itself, and a teleport that was under way is carried on. Not yet tested in the game.
- A car no longer ends up stuck half on a road's edge or against a guardrail after a teleport, or when picked from the vehicle menu with no car yet, as on every BeamMP join. Once the roads around it are loaded, a car that stands in something solid, on uneven ground at a road's edge, across the road or within 3 m beside it is set in the nearest lane, facing along the road. A car standing free in open ground, one you have already driven, and one that comes back where you left it standing free all stay where they are. Not yet tested in the game.
- Windows: starting while a screensaver is showing no longer crashes BeamNG.drive at its main menu. The app says so and waits until the screensaver is closed (two minutes at most). When the game does crash at its start, the app now says that it crashed and where its log is.
- BeamMP: after the game crashed or was closed by force during a multiplayer session, the next join no longer ends in an empty world. The copy of the mod the server had sent stayed behind and was deleted while the mod was starting; the app now removes it before the game starts.
- Baltimore, I-95 at the Fort McHenry Tunnel's west end: East McComas Street's kerb and the earth under it no longer lie about 1 m high across the motorway's lanes. An underwater tunnel now goes down right from its entrance where a street crosses just inside it, together with the last 60 m of the road outside, so the street fits on its roof. Before, there was no room for a roof and the tunnel stayed an open trench under the street for 335 m. The tunnel's northernmost tube still has a wall close to the lanes at its entrance. Measured offline, not yet tested in the game.
- Manhattan, the ramps between the Brooklyn Bridge and FDR Drive: the concrete walls up to 2.2 m high across all the lanes of three ramps should be gone. A low ramp passing under them was lifted up to 10 m to the height of the bridge beside it, because the map gives both the same layer; two such decks that the height survey measured more than 4.5 m apart are now kept apart. Measured offline, not yet tested in the game.
- Brooklyn end of the Brooklyn Bridge (40.7017, -73.9912): the walls on the lanes of the Brooklyn-Queens Expressway should be gone. Its lower roadway was built up to 3 m too high, inside the upper one, because the height survey's readings under the upper roadway were not used. The room between the two roadways, and over York Street under them, is still a little under 4.5 m in places. Measured offline, not yet tested in the game.
- The approach to Boston's Zakim Bridge (42.3755, -71.0735): the low walls on the lanes of the Leverett Circle Connector should be gone. Its one-lane and two-lane roadways were drawn wider than the room between them; where a one-lane highway bridge runs that close beside another, both now have narrower shoulders. Measured offline, not yet tested in the game.
- A bridge standing low over a street is now drawn with a thinner underside, as it already was over another bridge, so tall vehicles fit more often.
- Fort Pitt Tunnel, Pittsburgh: the two pointed spikes of ground, up to 6.7 m high, in the lanes at the tunnel's entrance should be gone. The tunnel's own road outside was taken for another road whose ground had to stay. Measured offline, not yet tested in the game.
- Tunnels no longer cut an open pit through the roads above them: where a road on the ground passes over a tunnel, the tunnel is now covered there, also under shallow ground. Before, a tunnel with little earth over it was dug as an open trench through every street above it (Porte Maillot in Paris, the I-579 ramps in downtown Pittsburgh, Boston's North End). Some streets with very little room above the tunnel are still cut. Not yet tested in the game.
- Tunnel mouths: a tunnel under a street right at its mouth no longer ends at a wall of earth; its floor and the road outside now meet on one slope (Porte Maillot in Paris). Where two tunnels merge, the soil over the longer one no longer lies across the road out of the shorter one (seen in downtown Pittsburgh), and the road out of one of two side-by-side tunnels no longer has a gap in the ground right after the mouth (I-664's Monitor-Merrimac tunnel in Virginia). Not yet tested in the game.
- Boston, I-93 downtown: the tunnel should now run under the city instead of in an open trench with the streets' earth lying across its lanes. A long tunnel that also goes under water had its floor pulled up to the street at every ramp joining it underground; now it stays below the ground there, and the ramps come down to it. Some of its ramps, and its north end, still have earth in the lanes. At the Fort McHenry Tunnel's west end, one tube's entrance no longer stands in a lane of the other's road. Measured offline, not yet tested in the game.
- Tunnels that merge or split underground (downtown Pittsburgh, the Porte Maillot in Paris, Ukishima in Kawasaki) should no longer have a wall of one tunnel standing across the lanes of the other; some exits still have soil or a low step in a lane. The tunnels now open into each other for as long as their lanes run together, closed to the ground around them, also where the road out of one tunnel's mouth still runs beside the other tunnel, and the soil over one no longer reaches into the lanes of the other. Where two such tunnels were built at slightly different heights, up to 2 m apart, the higher one's floor now comes down to the other's, as far as its slope allows, instead of leaving a step across the lanes. In downtown Pittsburgh a ramp's tunnel now goes on past the street over its mouth (Bigelow Boulevard over the Crosstown Boulevard's ramp), whose bank of earth stood 1-5 m high in the ramp's lanes. Measured offline, not yet tested in the game.
- On a busy PC the map, settings and welcome pages and the pause-menu tab could stay missing for minutes after a slow start or after joining a BeamMP server, and the map key did nothing. The pages now keep loading for as long as they need, each usable as soon as it is ready. Opening one too early shows a message, and the page opens by itself once it is ready; if you are driving by then, have opened another screen, or more than 30 s have passed, you get a message instead, and pressing the map key again cancels it. The welcome page appears late instead of not at all, once the car stands still. Not yet tested in the game.
- BeamNG.Earth starts when its usual port (47613) cannot be used, because another program has it or Windows reserved it (WSL2 with mirrored networking does, and the app stopped with "OSError 10048" before starting the game). The world server then takes any free port, still reachable from this PC only, and the game finds it by itself however it was started. The game now also checks that what answers is the world server of its own user folder, so two of them at once no longer mix. If the server still cannot start, the message says why in plain words. A BeamMP server that sends players an older copy of the mod still needs the usual port. If the app writes to another BeamNG user folder than the game uses, the game says so and the next start uses the right one. Two starts at the same moment leave one server, and an old server that runs but no longer answers is named as stuck.
- Highway bridges: far fewer low walls and barrier ends stand in or across a lane where roadways join, split or run side by side (measured offline, not yet tested in the game). Two decks side by side now meet halfway between their nearest lanes; before, a one-lane ramp took room from the road beside it and the wall stood in that road's left lane (Leverett Circle Connector in Boston; its two directions are mapped so close together that the wall is still tight beside both left lanes). Two decks 0.16 m or more apart in height no longer leave a kerb across the ramp, also where one of the roads is two-way (West Seattle Bridge, a ramp by the Zakim Bridge in Boston), and a bridge that narrows beside a rising ramp does so over about 20 m instead of at once (US 1 in Boston). A loop ramp now starts where the road before it ends (West Seattle Bridge at SR 99, where a whole slab lay across the lane). Median barriers follow the bridge as it is drawn, and the lanes of AI traffic follow the drawn lanes there, up to 10 m aside before. Real outer edges keep their walls.
- Highway bridges, more steps, holes and walls in the outer lanes closed (measured offline, not yet tested in the game). A ramp's deck coming down beside another road now narrows over about 20 m where it used to lose 2 m of its lane at once, a 3.7 m drop (I-264 in Norfolk). A wide deck beside a narrow one keeps its outer lane (holes on the approach to the Zakim Bridge in Boston). The railing of an exit's joint no longer stands in the lanes of the other direction (I-95 in Richmond). Two roads that leave a forked bridge side by side start at one height (a 1.5 m ledge in Prague). A ramp whose two parts were surveyed at different heights no longer climbs 1.3 m at once where they meet (I-610 in Houston). Connecting roads of three and more lanes are no longer drawn wider than a motorway, over the edge of the road beside them (a 3.7 m wall on US 13 in Norfolk). A bridge's girders no longer hang past its edge over the road beside it (I-610 in Houston).
- Closing holes in the outer lanes of bridges no longer costs headroom on the road below: a wide deck keeps the strip beside a narrower one, or fills a median, only where it leaves 4.5 m over a road or ramp under it, and a deck that is cut back leaves out the girders that would hang lower than that (the Zakim Bridge ramps in Boston, the Fort Pitt Bridge, I-264 in Norfolk). A ramp that comes down beside a street stays off the street's lanes until both are level within 10 cm; before, a corner of it up to 0.7 m high stood in two small streets in Richmond. Measured offline, not yet tested in the game. To go back: BNE_TRIM_TO_EDGE=off, BNE_GIRDERS_IN=off, BNE_GORE_LEVEL=off.
- Where a wide bridge deck splits into a road and a ramp, or a road and a ramp join into a wider deck (I-264 in Norfolk, the West Seattle Bridge, the Fort Pitt Bridge), its outer lanes no longer end over a 7-22 m drop: the ramp's deck now starts beside the road instead of on top of it, and thin gaps between two decks that meet at a slight angle are closed. Measured offline, not yet tested in the game.
- Ramps and carriageways that merge or part on a bridge (Fort Pitt Bridge, Tobin Bridge, West Seattle Bridge, I-95 in Baltimore) now share one height for as long as their decks overlap. Before, one could stand 0.3-1.5 m over the other along their seam, because a ramp was matched to its road before that road's own height was final, or was matched to a different deck above or below.
- Hampton Roads Bridge-Tunnel, north end: the newly built trestles no longer dip to the water with a 2.6 m drop across every lane. The height survey was flown before they were built and read the bay there; those readings, on the shore too, are now left out.
- Fort Pitt Tunnel, outbound: a service road ending between the bridge and the tunnel no longer raises a 0.4-0.9 m step across the lanes at the tunnel's entrance.
- Under a bridge deck that carries another deck close above it (the lower level of the Fort Pitt Bridge), there is more room for tall vehicles: the upper deck is drawn thinner there.
- Wide bridges whose two directions are drawn overlapping (the West Seattle Bridge) no longer lay one side's road over the other's lanes: where they overlap by more than 2.5 m at nearly one height, each side now ends at the line between them. Before, a step of up to 0.3 m ran along the inner lanes.
- Fort Pitt Bridge, Pittsburgh: the holes in the lower deck, where lanes fell up to 28 m, are closed. Decks that meet under a higher deck now go down with it together at their joint, instead of the joint staying up inside the higher deck.
- Flyovers built after the height survey was flown (a ramp at I-610 in Houston) no longer drop to the height of the road they cross: where the survey reads a flyover level with the deck under it, the computed height is kept.
- Ramps beside a highway (Houston, I-610 / US 59) keep their shoulders: a bridge deck next to a road on the ground was cut back to that road's paved edge, shoulder included, so cars on the ramp's own shoulder fell 5-9 m. It now stops at the other road's traffic lanes, and is not cut at all where a car fits under it. A bridge that only passes over a ramp at a slant no longer cuts the ramp's side away either.
- Fort Pitt Bridge, Pittsburgh, at the tunnel: the inbound (upper) deck now runs level into its tunnel at 248.4 m, the height it was surveyed at, where it used to sink 6 m to the hillside's ground. The 1-3 m ridge across the outbound lanes in front of the tunnel is gone (up to 0.9 m is left at the right edge): a side road there no longer lifts the ground at the tunnel's mouth. Bridges that go straight into a tunnel elsewhere follow the same rule.
- US 220 at I-581 in Roanoke: the two arms of the fork no longer stand up to 6 m apart. The survey there is older than the bridge, and only one arm knew it. Ramps up to a bridge now also stay low enough to pass under the next bridge over them.
- Where one bridge deck runs beside another that is 0.6-2 m lower (West Seattle Bridge), the higher one now has a parapet along that edge.
- A bridge that simply ends in mid-air on the map now has a barrier across its end.
- Tunnels where two ramps run into one shared tube and meet inside it: the tube now widens to hold both roads where they lie apart, near their entrances. Before, the tube had one width (the middle of their spread), so each ramp's outer edge ran 1.2 m through the tube's wall and the ground cut away beside it showed into nothing. At the Shuto Expressway's Ukishima junction (Kawasaki) the two ramps' entrances had 18-19 open squares each; now 3-5. Tunnels whose two bores run side by side at one spacing are unchanged. BNE_TWIN_TAPER=off turns it off. Not yet tested in the game.
- Guard rails between the two sides of a divided highway no longer stand in the middle of a lane. Where the two sides are drawn wide enough to overlap (I-581 in Roanoke), the median rail was pushed to one side's edge, which is the centre of the other side's lanes; it now stays between the two. A rail beside a road that is drawn wider in one piece than another now goes to the edge of the wider piece. A rail on the outside of a bend in a ramp no longer stands in its lane (it now goes to the ramp's edge there too). Measured on downtown Roanoke (36 tiles): rails standing in a lane (not between the two sides) went from 121 to 46; on I-581 north of downtown (16 tiles) from 14 to 2. A barrier on a bridge right above a ramp (Fort Pitt Boulevard in Pittsburgh) is no longer copied onto the middle of the ramp under it.
- tools/stress_native.py on Windows: when a run times out, the run itself is now stopped. Before, only the venv's python.exe stopped (on Windows it is a stand-in that starts the real Python as its own child), so the run kept going and held its stderr.log open. test_native_stress now passes on Windows.
- test_process_lifecycle passes on Windows: a stopped server takes as long to go as one `taskkill /T` of its processes, which took 4-8 s on a PC with 780 processes. The test now times one `taskkill` first and waits that long on top of its 8 s. It also tries again when it reads a fixture's file at the same moment Windows is still swapping the file in.
- In-game reports: a report the tester site turns away with "This computer is not set up to send reports" is now kept and sent again at the next start, so it is no longer lost. Before, it was marked failed for good, and every report sent before the tester's login was added was lost. On Windows, each queued report was also listed twice when the game started (the beamngearth and beamngEarth folders are the same folder there), so it was retried twice over.
- Windows: a cache whose folders are junctions (made with mklink /J, which needs no extra rights) into another cache is now left alone, as linked caches already were. Before, only symbolic links were noticed, so trimming the junction cache could delete the real cache's files.
- Windows: saved road plans are now written byte for byte as on Linux. The zip inside each plans file said it was made on Windows, so the same plans had different hashes for stores and BeamMP sharing on Windows and Linux.
- Tests: the link tests in test_cache, test_selfupdate and test_launcher_update run on Windows without the right to make symbolic links: test_cache uses junctions there, the other two skip just the link part. test_iso_epoch's graded-heights golden, left from 2026-12-18, is updated to the current grading.
- A tunnel under a road crossing over it is now sized to the room under that road at the point where the road crosses. Before, every stretch of a tunnel after its first was measured as if the road crossed at that stretch's start, so the tube could come out too low or too tall. In Seattle's SR 99 tunnel, one bore near the south portal was a 5.8 m low arch, although the street over it leaves 6.9 m of room. It is now a full tube, like the bore beside it. Nothing else changed at the 10 tunnel sites checked. Plans format 151.
- Houston's Galleria (I-610 / US 59): the top-level flyover no longer has a 60 m hole where a lower ramp runs under it. The ramp's end is held up by the road beyond it, so it stood only 1.4-4 m under the flyover and the overlap cut both road surfaces away: 5-8 m drops on every lane. The ramp now dips under the flyover and climbs back to its end at 5 %. Plans format 154.
- I-95 in downtown Richmond, northbound: a ramp deck no longer has a 1.45 m wall across all its lanes (and a 0.3 m one further back); on I-395 in Baltimore a deck had a 1.44 m one and a ramp junction 0.55 m. Making overlapping ramps one surface had moved the pieces of that one ramp to different heights where they join. The pieces of a bridge now meet at one height again after that step. Plans format 164.
- I-95 in downtown Richmond: two ramps meeting under the interstate's deck no longer stand 2 m apart where they overlap. The lidar had moved one ramp and not the other, so the road surface had a 2 m wall and a hole beside it. Ramps that overlap now stay one surface after the lidar heights go in.
- Bridges near Houston's Galleria (I-610) no longer fail to build. A bridge whose parts close in a ring left a gap in the heights the bridge over it had to clear, and that one gap stopped the whole group of bridges from building.
- I-93 beside Boston's Zakim Bridge: lowering a deck so it clears the deck above no longer lowers it onto a ramp passing underneath. The deck had come down to 1.9 m over that ramp, and the overlap cut a 10 m hole in the road.
- Tunnels with two bores sharing one tube, where one bore's entrance is further out than the other's: the stretch of the longer bore beyond the shared tube now has a tube of its own. Before, its lanes ran on with no tube and the ground was cut away around them, so you could see into nothing. Open squares at Shuto Ukishima's north entrances fell from 36-54 to 5-15. At the Ted Williams Tunnel's north entrances they fell from 87-101 to 8-9, and its south entrances' last 42-44 are gone. At the Fort McHenry Tunnel the east entrances fell from 24 to 5 and one west entrance's 19 are gone. tunnelscan: a portal face standing over the joint between a tunnel's floor and the next road piece (round a bend, or just past the floor's end) now counts as over the road ("lintel"), not as a proud slab. This cleared Fort McHenry's two west "proud" faces of 7.1-7.3 m, which were another bore's own portal.
- Double-deck bridges: where the lidar puts the upper deck lower than planned, the lower deck now drops with it and stays a full clearance underneath, instead of sitting so close that its road surface was cut away into a hole. On Boston's Tobin Bridge the lower deck was only 3.9 m below the upper one, and the lanes fell up to 28 m through the gap. Beside the Zakim Bridge the I-93 deck was only 2.8 m under the deck above it, with the same result.
- Where a bridge deck ends under a higher road, the deck it joins no longer starts at the wrong height. At the east end of the West Seattle Bridge, the eastbound deck ended in a 1.9 m drop to the next deck, below SR 99. It now meets that deck at the height the survey measured, with SR 99 6.6 m overhead. The I-5 Ship Canal Bridge decks in Seattle also lose some steps at their edges.
- Tunnels with two bores sharing one tube: the ground over the shared tube just inside its entrance is no longer cut away above the tube's roof. Before, it was cut at any height for up to 4.5 m behind the portal face, so you could look down through the ground into nothing. Open squares at the Ted Williams Tunnel's south entrances fell from 160 to 44, at Shuto Ukishima's from 55-73 to 36-54, and the Fort McHenry Tunnel's east entrances have none now (12 each before). To go back, set BNE_TWIN_MOUTH_CAP=off. Not yet tested in the game.
- Tunnels with two bores side by side: a short piece of one bore next to a long bore no longer takes the long bore's tube away. One of the Fort McHenry Tunnel's bores (I-95, Baltimore) had no tube over its lanes for 1.6 km, because a 4 m piece of the bore beside it was paired with it, and the shared tube round both was only 8 m long. The hole in the ground beside the west approach's open trench showed through to nothing (40 open squares there, now 3). Where two paired bores have different widths, the shared tube now reaches the outer edge of both roads. Before, it stopped short of the wider road's outer lanes: the Ted Williams Tunnel's 30 m wide I-90 and a 13 m ramp beside it got a 23 m tube. Open squares in the ground at the Ted Williams Tunnel's north entrances fell from 64-151 to 14-101. To go back, set BNE_TWIN_BOTH=off or BNE_TWIN_SPAN=off. Not yet tested in the game.
- Underwater tunnels whose bores run side by side: where one bore is covered and the one beside it runs in an open trench, the trench's road is no longer buried under the ground kept beside its neighbour. The Fort McHenry Tunnel's west approach had 8 m of ground across its opening and the Shuto Expressway's bores at Ukishima 4.7 m. A covered dip under a road crossing over it is now no taller than the room under that road allows (down to 3.6 m), so its roof no longer pokes through that road (Ukishima, Fort McHenry). Some mouths beside these trenches show more small holes in the terrain than before (Fort McHenry, the Ted Williams Tunnel). BNE_OPEN_OVER_KEEP=off and BNE_UW_ROOF_FIT=off turn the two parts off. Road plans near underwater tunnels are made again once (plans format 147).
- Where one bridge deck joins the next at a bend, their road surfaces now meet without a gap. Before, each deck was cut square to its own direction, which left a crack up to about 0.3 m wide across the outer lane, with the ground showing through (seen on the approach to the Liberty Bridge in Pittsburgh).
- Fewer holes, blocked entrances and concrete slabs inside underwater tunnels' dry stretches. Where a bore under dry land had a little less than 8 m of ground over it (a dip in the ground, or where bores fork underground), it was built as an open road with a portal at each end, in the middle of the tunnel: a hole in the ground on each side, ground across the openings and portal faces standing out of the ground. It is now a covered box, as long as there are at least 4 m of ground over the floor; real portals are unchanged. Tokyo's Shuto Expressway at the Ukishima junction (holes of 115-128 square metres and 8 m of ground across the openings where the Bayshore Route's bores fork), the Fort McHenry Tunnel (blocked entrances 16 -> 7, holes 34 -> 10) and the Ted Williams Tunnel's ramps (holes of 187-193 square metres) gain the most; Holland, George Massey, I-664 and the Aqua-Line itself are unchanged. BNE_UW_SHUT=off turns it off. Road plans near underwater tunnels are made again once (plans format 145).
- Pittsburgh's Fort Pitt Bridge: the decks next to its north forks are full width again. They were cut to 9-11 m for about 6 m about 10 m before each fork, so the outer lanes on both decks dropped 10-17 m to the deck or river below. A bridge deck is no longer cut back next to the end of another deck that it continues into or splits from.
- Underwater tunnels no longer rise and fall under the water: the floor goes down from each entrance to one lowest point and climbs from there. Before, it could climb up to the depth of a shallower stretch of riverbed and drop again into a dip just before the climb out. The Ted Williams Tunnel (I-90 under Boston Harbor) rose and dropped 0.3-0.8 m; the Fort McHenry Tunnel's bores up to 1.0 m; the Brooklyn-Battery Tunnel's two tubes about 8.7 m. All are now under 5 cm. The floor only goes deeper. Entrances, approaches, the 8 % limit and the 8 m of cover under the bed are unchanged (Ted Williams, Fort McHenry, Holland, Brooklyn-Battery, George Massey and I-664 checked). Road plans near underwater tunnels are made again once (plans format 141).
- Pittsburgh's Fort Pitt Bridge: driving outbound on the lower deck toward the Fort Pitt Tunnel no longer drops you into the river about 50 m before the tunnel approach. The lower deck had been pulled up to the upper deck's measured height where the two decks meet, so both decks were cut to half their width there. The lower deck now stays about 7.7 m under the upper deck, and it climbs at about 4 % instead of 14 %.
- The George Massey Tunnel (Highway 99 under the Fraser River, between Richmond and Delta, BC) is built again: both bores and the highway through them were left out, because the ground at the Richmond entrance stands on a hump over the approach cut and the tunnel floor could not get under the riverbank at the usual 8 % limit. An underwater tunnel that cannot be built at 8 % is now tried at 9 % and then 10 %, steepest just inside the entrance, before it is left out. Tunnels that already built at 8 % are unchanged (Fort McHenry, Holland and I-664 checked). Road plans near such tunnels are made again once (plans format 140).
- test_tq448_shed_memory passes on Windows: its stand-in pool processes' "ended" signal was a plain pipe, which Windows cannot wait on, so every process was left out of the retire request and 3 tests failed there (the server's real processes were never affected). test_budget no longer fails after test_shed in the same run: test_shed now puts back the cache sizes its memory-profile checks set.
- Grading: a street crossing a higher road's side band (the ease zone beside it) no longer drops a 4-9 cm ledge across its lanes where the band ends; its lanes start on their own profile at the band's edge and ease onto the higher road across the band (Shockoe Bottom's rail crossing, Richmond). Plans format 138, earthfast 708.
- test_pools no longer fails now and then on a busy machine: its burst and pool-gate tests held their jobs with short sleeps that could end before the test looked (3 of 3 runs beside 14 busy processes failed); the jobs now wait for the test to release them and the test waits on the pool's counts, not a clock (0 of 6 failed, the whole module twice).
- A street held level across the road it joins (living street, residential, unclassified) climbs back to its own grade on a curve bending no tighter than 80 m, not a 12 % ramp straight off the level: a steep street at a T in Shockoe Bottom, Richmond, sagged 0.2 m there (its ground's dip -0.21 -> -0.14 m). Plans format 134, earthfast 707.
- test_townsigns no longer fails now and then on a busy machine: its garbage check counts with LuaJIT's compiler off (compiled traces are GC objects, made in randomised numbers; 2 of 12 runs side by side failed, 0 of 24 now).
- After a teleport, the road under the car should come much sooner: the trees still being made for the place you left were not stopped and kept every road process busy for minutes, the new road waiting behind them, and the road plans of the place left are now given up part by part instead of finished. On a first visit to Baltimore (teleporting from the Inner Harbor to Locust Point) the road under the car came after about 95 s instead of over 5 minutes; a place visited before is faster. Not yet tested in the game.
- On Windows, a road tile that was built before all its inputs had come, and that the car had then left, could keep its "built short" state, so on the way back it waited longer than it should before being built again: two moments of the drive in one step of the Windows clock (about 16 ms) were taken for the same one. Not tested in the game.
- Where a footpath or sidewalk crosses a railway right beside a street that meets the tracks, the concrete walkway panel laid between the rails should no longer stick out into that street's lanes as a 12 cm ridge: the panel now stops at the lane's edge, or is left out when it would sit in the lanes. Only streets that cross the tracks kept their lanes clear before. To go back, set BNE_RAIL_PANEL_LANES=off.
- Where a motorway's bridge runs beside a ramp or carriageway on the ground at a split or merge, the bridge's concrete side and girders should no longer stand in that road's lanes: a bridge deck beside a ground road running along it a little lower or higher (0.3-4.5 m) now ends short of that road's lanes, its asphalt with it. Offline at a split of I-264 in downtown Norfolk a 40 m concrete wall 0.3-2.2 m high, up to 3.2 m into a ramp's lanes, is gone; Springfield's interchange and two other interchanges checked came out the same as before. Not tested in game yet.
- After a jump to a place that is still loading (the game's drop at camera, a switch to a far car) on a slow, low-memory load, the hold ("Waiting for collision to load here") should no longer let the car go before the streets round it have collision: while their road tiles are still coming in, it now waits on (3 minutes at most) instead of letting go after 20 s. In an autodrive test in Manhattan the car was let go, stood on a surface 4.4 m under the street for 30 s and was thrown up when the street arrived. Not tested in game yet.
- After a teleport, the last place's road graph leaves the game's map at once instead of staying until the new place's graph arrives: its nodes stood anywhere in the new place, and the AI, the GPS and the autodrive test tool used them (one put a test car in Baltimore's harbour).
- The tree tests no longer fail now and then on a busy machine: every tree timer goes through one clock the tests stop.
- The GPS keeps driving routes off ferries and water taxis: a route with a ferry is planned again without it where a road goes round (Valhalla, no ferries), and one that has to take a ferry says so; the autodrive stops at the ferry's terminal, and its recovery never sets the car past a ferry or into water (an autodrive test near Baltimore's Harbor Connector ended in the harbour).
- tools/build_native.py installs the module from CARGO_TARGET_DIR when it is set (a short target folder on Windows): before, the build compiled and then failed copying from the crate's own target folder.
- The teleport hold ("Waiting for collision to load here") no longer lifts a car that is already standing on the ground about a metre and drops it when the ground loads (the GPS autodrive's recovery near Baltimore's Locust Point dented the car, damage 288): it judges by the car's lowest point, lets a standing car go where it is, and sets a car sunk into the ground only 0.3 m over it.
- No part of a walkway bridge (footbridge) stands on a road's lanes any more, whatever share of it runs along the road: where its deck or concrete parapet would stand on a street's carriageway without clearing it (a sidewalk that leaves the street's bridge further on, a footbridge end landing on a street) that part is left out and the rest keeps its deck at the same heights. The laptop tester's autodrive crashed 12 times into such a parapet's end on South Jefferson Street in Roanoke. Not tested in game yet (BNE_FOOT_TRIM=off brings the old behaviour back).
- A bridge's sidewalk mapped as a footway of its own no longer gets a second deck with 1.1 m concrete parapets standing on the street's edge: a walkway bridge running along a road bridge (most of it within the road's half width plus its sidewalk and 1 m, roughly parallel) is now left to the road's deck, which already draws its walks. Offline at West Summit Hill Drive in Knoxville the concrete wall 0.8 m inside the street's lanes is gone; a footbridge further from a road bridge still has its own deck. Not tested in game yet (BNE_FOOT_SIDEWALKS=on brings the old behaviour back).
- A railway running in or across a road that dips or climbs away from a junction should no longer stand its ballast and rails up to 0.9 m proud on the lanes: whether the road meets the track at its level is now read from the road's own height every 2 m by the track, ignoring dips no road could follow (a cutting it passes over). Offline at Norfolk's Lambert's Point the 9 places where an active line's ballast stood on a yard road are gone. Not tested in game yet. Places you have visited should be planned once more (road plans format 124).
- Old disused or abandoned railway tracks lying at the edge of a road (often a yard road beside an old siding) no longer leave their rusty rails, sleepers and overgrown ballast standing 0.4-0.7 m proud on the lanes: where such a track's sleepers would reach a road's lanes, it is now set into the road like a street track, flush with the surface. Lines still in use beside a road are unchanged. Offline at Richmond's Acca yard and in Manchester the 18 places where old track stood on a service road are gone. Not tested in game yet. Places you have visited should be planned once more (road plans format 123).
- Level crossings over more than one track on a sloping street should no longer leave the far track's rails, sleepers and ballast standing 0.4-0.7 m proud across the road: whether a road crosses a track at its level is now judged by the road's height at the track, not at the far end of a long mapped stretch of it. Offline at Morgan Street in Knoxville's Old City (four crossing rows over a double track) the obstacle across the street is gone. Not tested in game yet. Places you have visited should be planned once more (road plans format 120).
- A railway running along a narrow road, inside the edge of its lanes, no longer leaves its stone ballast lying 15-30 cm proud across the lanes: the track is now laid flush with the road like a street track, on any road up to about 6.7 m wide where it lies at least 30 % of the half width in from the edge (it used to need a full 1 m). Offline at Richmond's Canal Walk (CSX by the service road at 37.5316 N, 77.4310 W) 19 ballast lumps 0.15-0.31 m high over the service road went to none, and at Norfolk's Lambert's Point the ballast over yard roads went from 50 places to 24. A road that just ends at a track is still not counted. Not tested in game yet.
- Long railway viaducts in cities should no longer lie across the streets under them: a rail bridge longer than 120 m is now raised to about 3.6 m of headroom over each road that passes under it (away from its ends), with its ramps, where it was lower. Offline at Richmond's Main Street Station 8 of 21 roads under rail bridges had less than 2 m (the lowest 0.24 m, a wall across the road); the decks over all 8 now leave 3.8-4.6 m, and the decks that were already high enough keep their height. Not tested in game yet. Places you have visited should be planned once more (road plans format 115).
- Streets under those raised railway viaducts are no longer dug down under them as well: on fine (lidar) elevation a road under a long rail bridge, away from its ends, keeps its own ground, as the bridge already rises over it. Offline at Richmond's Main Street Station the 21 roads under rail bridges had been dug down up to 1.4 m (19 of them more than 0.1 m); now 11 by more than 0.1 m and none more than 0.34 m, with 3.3-4.5 m of headroom under the decks. Short rail bridges, and roads with a height-limit sign above the 3.6 m the bridge rises to, are still dug for what they need. Not tested in game yet (road plans format 118).
- Footbridges over streets should no longer lie across the lanes: a footbridge is now checked against every road under it, even with a railway nearby, and rises to 4.5 m of headroom over the road (with ramps no steeper than 1 in 8; where the ramps cannot reach its ends, the ends stand up as at stairs). It used to be left out, or, with a railway in the tile, lay 0.6-2.1 m over the road (Roanoke's footbridges by Market Street). A footbridge that would have to rise more than 6 m is still left out. Not tested in game yet.
- Bridges over water no longer sag down to the surface where the height survey saw the water instead of the bridge (Route 122 over Smith Mountain Lake, the Hampton Roads Bridge-Tunnel). Long sea bridges the survey does not cover, such as the Chesapeake Bay Bridge-Tunnel, now stand clear of the water instead of just above it.
- The Chesapeake Bay Bridge-Tunnel's islands now rise out of the bay, near and far, instead of lying at the waterline with their buildings floating above them, and the road comes down from the island to the tunnel. The same goes for other man-made tunnel islands the height data missed. Their real height is not in the data, so it is an estimate.
- Undersea tunnels no longer feel wavy: the road goes down and comes up again in one even curve instead of following every step of the seabed (Chesapeake Bay, Hampton Roads and Monitor-Merrimac tunnels).
- Hampton Roads Bridge-Tunnel: service roads no longer lie as a wall or mound of earth, about 3 m high, across the motorway at the tunnel's entrances. The same is fixed where a service road crosses the sunken road to a tunnel elsewhere.
- Falling through a bridge that had not loaded yet no longer puts the car back in the same spot over and over, undoing your own reset or teleport. It is now set back only where something holds it, and never twice to the same place.
- BeamMP: everyone on a server now sees the time of day the server sets. Before, a player whose sky was on Manual (changing the time once was enough) kept their own time, so one saw midday and another dusk. A change you make on such a server is put back with a message; your own setting returns when you leave.
- BeamMP: a car held at the edge of the loaded ground no longer floats up into the air.
- While driving, the ground should turn plain brown for a moment less often: the game now waits longer for the ground's picture when there is room to. At very high speed it can still happen. The next piece of ground also no longer waits many seconds for its picture before it is sent, which could stop the car at the edge.
- Mapped parking lots are now flat, or evenly sloped, instead of following every bump in the height data. Lots on steep or terraced ground keep their shape, and underground, multi-storey and rooftop car parks are left alone.
- Lakes that were low on the day they were surveyed (Smith Mountain Lake) now stand at their normal level, side arms included, so docks and boat houses are at the water instead of behind a strip of bare bank. This needs the lake's level on the map, and a lake that was more than about 3 m low is left as it was.
- Boats at lake docks now float on the water instead of lying on the lake bed.
- Low land near the coast (Cape Canaveral) is no longer drawn mostly as water from a distance. Some low spots beside lagoons still are.
- Motorway sides that have no name on the map, or different names, are no longer drawn over each other (I-581 in Roanoke, the Hampton Roads bridges, the A23 in Vienna): each side is narrowed to the room it has.
- Divided country roads keep their grass median where the two sides run close together (US 220 south of Roanoke); before, the paved shoulders covered it. A four-lane piece of a divided town road is no longer squeezed to a single lane at a junction (Mercury Boulevard in Hampton).
- Some two-way streets were drawn as narrow one-way roads near a junction with a divided road, sometimes pointing the wrong way. They are two-way at full width again (Pell Avenue and North Main Street in Rocky Mount).
- Road widths fit better: named access streets, and in the US driveways that join two streets, are as wide as a street instead of a single track; short turning lanes between ordinary roads are no longer as wide as a motorway ramp; one road no longer jumps between town and country width; and a road that goes straight on at another width now eases into it.
- Turning into a paved driveway or service road no longer means a dip and then a bump at the edge of the street.
- Ground beside narrow roads and ramps is no longer flattened much wider than the road that is drawn on it.
- Fewer obstacles stand on the road: traffic signals and poles keep off the paved corners of country junctions, sidewalks stop where they would run into another road, and guard rails beside one carriageway no longer stand in the lanes of the next. Some guard rails still do where bridges run side by side.
- A whole square of road, about 250 m across, no longer goes missing because of one bad point in it (seen at the Hampton Roads Bridge-Tunnel).
- Large rail yards show their tracks again: before, some tracks were left out and most of the rest had no sleepers. In a very large yard the sleepers are spaced wider, and a few tracks may still be missing.
- Tall steel masts mapped as buildings, such as the lightning towers at Cape Canaveral's launch pad 39B, are no longer drawn as office towers with windows.
- Reduced the chance of a dip or a bump in a street where a highway ramp ends at it (a player's report from Rocky Mount, Virginia: up to about a foot on North Main Street at US 220's ramps): the ramp now meets the street's height instead of the street bending to the ramp's. Off by default: start the server with `BNE_LINK_YIELD=on` to try it (it is not on the settings page yet). Not yet checked in a game.
- A building over a tunnel's mouth should no longer close the tunnel with its walls where part of it reaches down into the road's cut (a player's report: the building over I-664 at the north end of the Monitor-Merrimac tunnel, Newport News). Not yet checked in a game.
- With "More undersea tunnels" on, a tunnel whose portal island drops off too steeply for the usual 8 % ramp should now be built with a ramp of up to 15 % instead of being left out (both tubes of the Monitor-Merrimac tunnel). Not yet checked in a game.
- The ground under the ends of an overpass should now slope down toward the road below, as at a real bridge, instead of standing as a block of earth right under the deck for several metres (a player's report: "land in the overpass" where Main Street crosses US 220 in Rocky Mount, Virginia). Where the road below runs close to the bridge's end the bank beside it is lower than before but still steep. `BNE_ABUT_SPILL=off` brings the old shape back. Measured offline, not yet checked in a game.
- The Add-ons page, the messages about restarting the world server, the message about a wrong BeamNG user folder, the aircraft credits and a few smaller texts are now in all 13 languages; they were English only. An add-on's own name, description and options stay as its author wrote them. Not tested in the game yet.
- The world map no longer keeps a grey square where a map picture was removed while the map was open, for example by Clear cache: it asks for the picture again, up to three times. Not tested in the game yet.
- "Clearing..." and an open "Change..." on the settings page now end at once, with the reason, when the BeamNG.Earth app goes away, instead of waiting for minutes. Not tested in the game yet.
- "Remove from my list" on the Add-ons page keeps the page open with the reason when it is refused; before, it went back to the list without a word. Not tested in the game yet.
- 3D map: Esc closes an open menu, box, list or search first, and the map only when nothing is open. Not tested in the game yet.
- The status bar no longer goes back to a street you already left when the names of a new region arrive late, and after a teleport it no longer shows the old place. Not tested in the game yet.
- World map: in languages with longer words the buttons of the top bar no longer break into two lines over the GPS box, and the GPS box no longer runs under the places panel: both take another row where they need one. A place, an area or a player's name in the lists is readable in every language (its buttons go under it where there is no room beside it). Not tested in the game yet.
- World map: "to next stop" no longer sticks to the time before it ("1 h 30 minto next stop"), here and on the 3D map. Not tested in the game yet.
- World map: Esc with a menu, box or list open closes that alone, as on the 3D map: the map stays where it was. Not tested in the game yet.
- The map key opens the map at the first press again after a level change with the map open. Not tested in the game yet.
- The street lamp settings, the memory, cache and gravity lines, the connection word, the wind's direction and the short loading texts are now in all 13 languages. Not tested in the game yet.
- Add-ons page: installing, starting or adding an add-on, the list and an add-on's own page end with "No answer from the server" when none comes, and the buttons work again. An add-on the game refuses to hand over no longer stays at "installing". Not tested in the game yet.

## 1.11.5 beta (2026-12-20)

**TLDR: which file do I need?**

| Your system | Download (direct) | Then |
|---|---|---|
| Windows PC | [BeamNG.Earth-1.11.5-beta.exe](https://github.com/TecnaGamer/BeamNG.Earth/releases/download/v1.11.5-beta/BeamNG.Earth-1.11.5-beta.exe) | Start Steam, double-click it (if Windows warns: More info, then Run anyway), keep the console window open. |
| Linux PC or Steam Deck (Desktop Mode) | [BeamNG.Earth-1.11.5-beta-x86_64.AppImage](https://github.com/TecnaGamer/BeamNG.Earth/releases/download/v1.11.5-beta/BeamNG.Earth-1.11.5-beta-x86_64.AppImage) | Start Steam, make it executable (`chmod +x`), run it. |
| Hosting a BeamMP server | [BeamNG.Earth-BeamMP-Server-1.11.5-beta.zip](https://github.com/TecnaGamer/BeamNG.Earth/releases/download/v1.11.5-beta/BeamNG.Earth-BeamMP-Server-1.11.5-beta.zip) | Unzip into your server and add BeamMP's own server program from their releases. |

Not sure? Windows: the `.exe`. Linux or Steam Deck: the `.AppImage`. Then in the game: Freeroam, pick the **BeamNG.Earth**
level. Step by step: [Install and play](https://github.com/TecnaGamer/BeamNG.Earth#install-and-play).
Help: [discord.gg/tgf](https://discord.gg/tgf) (#beamng-earth). All files: [the release page](https://github.com/TecnaGamer/BeamNG.Earth/releases/tag/v1.11.5-beta).

Checked on BeamNG.drive 0.41.0 (0.41.0.0.332972): the game loaded the mod and tools/compat_check.py passed all 21 of its checks; driving has not been tested there yet. 0.40.6 was last driven and tested with 1.11.4 (0.40.6.0.312033) and was not run again for this release.

### Changed
- The game should no longer use the shared road decision archive for anything you drive on: road plans and road facts should now be made on your computer. The archive itself stays switched on in the download settings, but this release takes nothing from it (a teleport may still download some archive data that then goes unused), so the only changes you should notice are the one-time re-plan and the BeamMP sharing restart below; not yet checked on a full first visit in a game.
- Places you have visited before should be planned once more after this update (a one-time slower first visit to each place; in the US this may also download that place's lidar road heights again, up to about 50 MB a cell, and if a download fails the game should fall back to its estimate), because releases since 1.11.4 beta may have kept road plans, terrain and lidar road heights made with the shared road decision archive's answers. Everything saved before this release is ignored rather than deleted (a partly downloaded lidar measurement from an earlier release is left in place too) and should simply age out. Not yet checked on a full revisit in a game.
- BeamMP plan sharing should start fresh with this release: players on earlier releases should plan locally rather than share with players on this one, and a server running the plan share helper should use this release's helper. With the default download settings you should still receive compatible plans that helpers share, but your game should not upload new ones.
- Overture's 2026-12-16 release (schema 2.1.0) should now be accepted when the project's data switch names it (the game picks Overture's release from it at start, without an app update): only the order of the bbox fields changed in the parts we read. Until then, or if the switch cannot be read, the game should keep the release it used before (2026-11-18 by default). Not tested on a full first visit in a game.

### Known issues
- The first visit to each place after updating should be slower than usual, once (see the re-plan entry above): in the US it may also download that place's lidar road heights again, up to about 50 MB a cell, and if a download fails the game should fall back to its estimate. Places you visit again afterwards should load as before.
- Far terrain: old distant ground tiles may pile up while driving far and fast. After a move of the world origin (about once a mile at about 135 mph) the previous tiles stay drawn until the new ones replace them; most should clear within seconds of stopping. We could not measure a frame-time cost; no fix is planned for now. Please report slowdowns or memory growth on long drives.
- Three of our automated checks (the Lua tree-drawing garbage count, a 5 s far-tile timeout and a late far-ground terrain_ready in a long test drive) failed once each on a fully loaded test machine and passed on every rerun alone. We believe they are timing flakes in the checks, not game bugs; we have not seen either in a game.

## 1.11.4 beta (2026-12-16)

**TLDR: which file do I need?**

| Your system | Download (direct) | Then |
|---|---|---|
| Windows PC | [BeamNG.Earth-1.11.4-beta.exe](https://github.com/TecnaGamer/BeamNG.Earth/releases/download/v1.11.4-beta/BeamNG.Earth-1.11.4-beta.exe) | Start Steam, double-click it (if Windows warns: More info, then Run anyway), keep the console window open. |
| Linux PC or Steam Deck (Desktop Mode) | [BeamNG.Earth-1.11.4-beta-x86_64.AppImage](https://github.com/TecnaGamer/BeamNG.Earth/releases/download/v1.11.4-beta/BeamNG.Earth-1.11.4-beta-x86_64.AppImage) | Start Steam, make it executable (`chmod +x`), run it. |
| Hosting a BeamMP server | [BeamNG.Earth-BeamMP-Server-1.11.4-beta.zip](https://github.com/TecnaGamer/BeamNG.Earth/releases/download/v1.11.4-beta/BeamNG.Earth-BeamMP-Server-1.11.4-beta.zip) | Unzip into your server and add BeamMP's own server program from their releases. |

Not sure? Windows: the `.exe`. Linux or Steam Deck: the `.AppImage`. Then in the game: Freeroam, pick the **BeamNG.Earth**
level. Step by step: [Install and play](https://github.com/TecnaGamer/BeamNG.Earth#install-and-play).
Help: [discord.gg/tgf](https://discord.gg/tgf) (#beamng-earth). All files: [the release page](https://github.com/TecnaGamer/BeamNG.Earth/releases/tag/v1.11.4-beta).

Works with BeamNG.drive 0.40.6 (driven and tested on 0.40.6.0.312033 with tools/compat_check.py). Also loaded and checked on 0.41.0 (startup, the engine patches and the UI pages with tools/compat_check.py); driving has not been tested there yet.

### Added
- The mod's in-game interface can now be shown in any of the 13 BeamNG.drive interface languages (English, German, Spanish (Spain and Latin America), French, Japanese, Korean, Polish, Portuguese (Brazil and Portugal), Russian and Chinese (Simplified and Traditional)): settings, pause menu, maps, welcome screen, HUD messages and dialogs. It follows the game's language by default, or pick one under Interface language in the settings. Translations by ProGraMajster (GitHub #1484), prepared with AI assistance and awaiting review by native speakers; wording may be off in places, and missing text falls back to English. Not yet checked in the game by us. The Add-ons page is still in English for now.
- Add-ons can ask for a place's address, phone, website, brand and category with `api.placeDetails` (modding API 1.14; thanks evengineer1ng, #1566). It reads the Overture place tiles already on this computer and should send nothing over the network; a place whose tile is not on disk (and not read lately) comes back as missing. Covered by unit tests, not yet tried in a game.
- Graphics settings should now let you adjust street lamp brightness, glow and beam width during a drive. All three default to 100% (thanks Maverick568, #1651). In-game verification is pending.
- Groundwork for a New Zealand look, from thrashcardiom (GitHub #1574): the mod now references the game's stock tree shapes for New Zealand, a thick bush ground-cover floor, and one new roof material. The roof material is used by the New Zealand buildings, the tree shapes by the New Zealand trees and the bush floor by New Zealand's forests (the next entries). The LINZ and Mapillary proportions behind the plan are development references, not data this update uses.
- New Zealand buildings, from thrashcardiom (GitHub #1574): mostly single-storey houses with wide eaves, painted steel roofs and weatherboard, plaster or brick walls, chosen from street photos. Places outside New Zealand should keep their current buildings. The trees and the bush floor are in the next entries; other surface changes may follow in later updates. Not yet checked in the game by us; houses in tiles you visited before should be rebuilt when you revisit them.
- New Zealand should now get its own mix of trees and bushes, from thrashcardiom (GitHub #1574): stock tropical broadleaves in the north giving way to dark evergreens further south, radiata pines, a few palms on low ground in the north, and New Zealand's own bushes in place of the generic and desert ones. Towns keep some European trees, more in the south. The mix is a first version and not yet checked in the game by us. Other places should look the same as before, but trees you have already visited are rebuilt once on your next visit.
- New Zealand's forests should now have a bush floor, from thrashcardiom (GitHub #1574): tree cover in New Zealand uses the bush ground layer from the groundwork above (ferns and bush plants, no grass under the trees) instead of the usual forest floor, and stays bush on slopes up to about 50 degrees, where other ground turns to rock from about 35. Mapped glaciers should leave the bush floor uncovered, as they already did the forest floor. Other countries should look the same as before (checked byte for byte against the previous code in tests). Not yet checked in the game by us. Areas you have already visited are rebuilt once on your next visit.
- A setting "Borrow game cores when behind" (Performance page; on by default, as before) lets players stop the world server from borrowing the game's CPU cores on top of its own core count, after a teleport or while driving with the world behind (GitHub #1643). Turning it off may keep the game smoother on busy CPUs but may make the world load more slowly, mostly at high speed; it takes effect when the world server restarts. Full priority loading is a separate setting and works as before. Not yet tested in a game.
- The launcher's own messages and questions should now follow your system's language in the same 13 languages (`--language pl-PL` or `BNE_LANGUAGE=pl-PL` picks another); anything missing or unreadable in a translation falls back to English, and the BeamMP install question also shows the English notice beside a translation. By ProGraMajster (GitHub #1484), awaiting review by native speakers; not yet checked by us on Windows or Linux.

### Improved
- Trees and street props, power plant plumes and a few background modules may now do less Lua work, with fewer allocations per frame (fewer new tables, timers and text keys on frames where nothing changes; a quicker check of the trees near town signs and traffic lights). This may reduce frame-time cost while driving and standing still; it was measured only in stubbed tests (the same trees placed in the same frames), not yet checked in a game.
- Short, narrow footbridges (about 35 m long and 3 m wide or less, OSM bridge=yes) should now look lighter: a thinner deck with open metal handrails and posts you can collide with, instead of solid concrete parapets. Footbridges should also take their mapped walking surface (concrete, asphalt, wood, metal, pavers or setts) and width where OSM gives one. Covered, movable and other special bridge types should keep the solid deck where the bridge type is available in the map data (it may not be until the next weekly map tag update). A footbridge within about 0.3 m of 35 m long may get open rails in one map tile and a solid parapet in the next (cosmetic; known limit). Thanks teddante. Not yet checked in game.
- The fine ground grain texture is now a compressed BC7 file (a quarter of the size), which should stop the game's "only RGB formats are supported!" log error for it; the grain may look very slightly different up close. Not yet checked in a game (thanks wyo-backroads).
- Junction cut handling is a little faster on dense tiles (305 -> 255 ms on one dense 512 m tile in the author's measurement; thanks Paul-CodeGH), and the curve ends at junctions are now made identical across CPU types (sign of zero). Checked bit for bit against the old code on generated cases; not measured on every machine.
- World generation may be faster on repeat reads of the same map data, for machines with about 14 GB of RAM or more (measured on a Steam Deck and a PC): the server now keeps more decoded map data in each process, using up to about 224 MB more memory per server process for it (we saw no rise in the main process in our tests). In our Paris test on a Steam Deck and on a PC, the first minutes of a new place settled about 40% sooner; it is not measured on every machine, and with the automatic memory setting, machines with less than 14 GB are unchanged. The first visit after updating rebuilds already cached areas once.
- Low-memory machines on the compact small tier now schedule their shared road processes by job type, so they should receive roads and trees sooner and distant buildings later. The Paris baseline run was measured before this change; the change itself is not yet measured.
- Distant tiles are now sorted by camera distance once per frame instead of once per imported tile, and that work is skipped on frames where nothing can load; this may reduce frame-time spikes while streaming (thanks Paul-CodeGH). Not measured yet.
- Low-memory machines should hit their memory limit later while a new place is built, because the server now drops some cached road data when memory runs short and when a worker is replaced. The first visit after updating rebuilds already cached areas once. How much memory this saves is not yet measured.

### Changed
- The imagery credits should now mark changed data and carry the required years and wording (for example Spain's, Czechia's, Japan's and the German states'); no imagery source was removed.
- Update now (in the game, and the launcher's update question at start) should now install only the version it showed you: if a different release is offered by the time the download starts, it tries to stop and ask you to look again instead of installing a version you did not see. An older copy of the mod that cannot say which version you chose should now say it needs a restart instead of downloading. BeamMP setup in the launcher now installs only on an explicit yes ("y", "yes" or the word for yes in your language, such as "sim" or "tak"); Enter, a single "s" or anything else skips it (before, Enter installed it). By ProGraMajster (GitHub #1484); not yet checked in the game by us.
- Small young trees under about 4.5 m tall (a tall tree drawn scaled down) may now be driven through instead of stopping the car dead; taller trees, small mature trees such as olives and junipers, rocks, barriers, poles and signs should still collide as before. This may also reduce collision work in young forests. In one Paris check (an offline test), 208 of 218 small trees (3 to 4.4 m) stopped being solid and taller trees were unchanged. Not yet checked on a real drive (thanks OmdevShastri).
- Airports (unit G of GitHub #1588, XavierCraggs): far terrain more than about 5 miles (8 km) away should no longer show runway grading or airport smoothing; before, the coarse far tiles did show it. Road tiles and far bridges are rebuilt once after this update for everybody (also with airport grading off), and may be rebuilt again when the weekly airport data update arrives, which can add a little loading then. Not seen in a game yet.

### Fixed
- Detail ground mode: the world server could render the ground photo of the block you were parked on again and again (hundreds of times in a test drive, about once a second), when one part of the server still saw some map data as missing while another saw it as ready. It now waits before trying again when nothing changed (5 seconds, doubling up to a minute), and tries again at once when new data, a snow change, a new photo size, a rebuilt block or a restarted worker process arrives. This may reduce server CPU use and frame-time spikes on first visits; not yet checked in a game.
- Mesh ground mode: after a move of the world origin, a strip of the old distant ground could vanish before its new ground was shown, opening a gap to the sky at the far edges (seen in a test case next to two new world-grid tiles). The old ground should now stay until ground that fully replaces it is drawn. Not yet checked in a game.
- Mesh ground mode: after a move of the world origin, old distant ground could also vanish where a new tile the server counted as sent never arrived, or while a tile sent again was still loading, leaving a gap to the sky there. That old ground should now stay until the new tile over it is shown or the server replaces it. Not yet checked in a game.
- Distant ground: a distant ground tile that failed to load should no longer count as shown. The ground it was replacing should now stay until a good copy arrives, instead of leaving a gap to the sky there. Not yet checked in a game.
- Game pop-up messages (for example the other-map-data notice with a player's name, or the BeamMP recommendation) should now show their text as written, instead of reading brackets, braces or tags in it as formatting.
- Elevation: in a session that reads the live tile endpoint (the start with no usable archive), a tile whose upstream answer changes during the session should no longer be kept in built roads, plans or items under one set of data and then another. The server now keeps one answer ledger per start; a read that disagrees with the first answer is never kept, though the world may show a height step there until the server restarts. Needs the new native module (earthfast 702). Not measured on a full first visit, and this does not claim to rebuild every first visit (thanks to the reviewer who found it).
- Picnic tables beside roads could stay missing on later visits when an area first loaded while their map data was still downloading; those road tiles should now be rebuilt in the background, so the tables may appear on the next visit.
- Winter roads: icy roads may be easier to climb. The grip of `wet_ice` is raised (from `0.07/0.05` to `0.13/0.10`, up to `0.17/0.13` with worn wheel tracks, Stribeck speed `1` to `2` m/s) and warm `ice` at `-1 °C` from `0.08` to `0.14`, and road grit now also applies to `wet_ice` and `frost` (GitHub #1668). Thanks to OmdevShastri; they saw a 4x4 hold icy grades in the game, we have not driven it. Not seen in the game by us.
- The map data cache's uncompressed copy (`mapdata-mirror` in the cache folder) should now stay closer to its size limit during long sessions on all systems, also when the world server's helper processes write most of it. The trimming now happens only in the main server process (helpers just report how much they wrote), so one trim runs at a time. On Windows a file that is still in use may keep its folder counted until a later trim, instead of being left behind uncounted. The trimming only ever touches files and folders in the exact shapes the mirror itself writes, so anything else in that folder is left alone, and it is the only unattended deleter of mirror files. Folders that older versions already left behind are not removed automatically: pressing Clear cache in the settings once should remove most of them, though on Windows Clear cache may itself leave a folder behind if one of its files is in use at that moment. Covered by unit tests only; not yet checked in the game or on Windows. Thanks CodeWMLandfill (#1660).
- Rarely, a quick (enlarged) aerial photo tile could come from a different photo source when the server's image cache dropped the tile it was enlarged from in the middle of a request; it should now keep the intended photo. Not seen in a game; found in a code review (thanks wyo-backroads).
- Road widths, lane counts, ramp lanes and lane tapers next to map data that had not loaded yet (or failed to download) should no longer stay that way for the rest of the session; they are made again once the data is there. Not seen in a game yet; found in a code review.
- Roads where map cells meet should no longer mix older and newer map data, or keep lane splits, lane rows or road heights made from a neighbouring cell whose data had not fully loaded (a stand-in cell, lane tags that could not be joined, or rail, lane or road-detail data that became available only after the roads were first loaded); such roads should now be built again from the complete, current data. Most players should never have seen this. Not seen in a game yet; found in a code review.
- Tunnel entrance heights near bridges should be more consistent across build orders and saved areas. Roads near such tunnel entrances may be planned again once after the update. Some differences at tunnel entrances may remain.
- **Games with the download cache on an external hard disk (Windows) should keep up better on new ground.** The server's lock and claim files, about a quarter to a third of the cache drive's file creates and deletes, now go to the temporary folder when the cache is on a local hard disk of its own and the temporary folder is on another local drive (`BNGE_LOCKS_LOCAL`: `auto` by default, `on`, `off`). Modelled, not yet measured on a hard disk. With `auto`, nothing changes on a drive that reports itself as an SSD; a drive that does not answer the question (some USB adapters) is treated as a hard disk, and `on` moves the files whatever the drive type. Neither `auto` nor `on` moves them when the cache is on a network drive, its drive is shared with other PCs (a Windows share), another PC's server used it in the last 30 days, or another server is already running on it (a second server on this PC follows the first one). A server that cannot tell where the cache's other servers keep these files keeps its own in the cache and says why in its log; one that sees another PC's server running on the same cache with its files moved should refuse to start and say why, rather than repeat that server's work. Thanks to Iliyarne.
- Revamped roads (preview): ramps that merge into a motorway at an angle should keep their own lanes up to the merge. Not a full fix; some gaps remain.
- Road heights at tunnel entrances near places whose map data was briefly incomplete should no longer be saved from that incomplete data; they are built again once the data is complete. Not seen in a game yet; found in a code review.
- Gas stations and EV chargers near places whose map data was briefly incomplete should no longer be kept in the wrong place afterwards; they are placed again once the data is complete. Not seen in a game yet; found in a code review.
- Speed-limit signs near bridges and tunnels, placed while the map data next to them was briefly incomplete (or before the lidar for the place was in), should no longer stay in the wrong place for the rest of the session; they are placed again once the data is there. Not seen in a game yet; found in a code review.
- In Germany, a drive lane inside a bus station should now get the same road surface every time, instead of sometimes taking the surveyed surface (for example cobbles) and sometimes not, depending on what else was built first. German road details are worked out again once. Not seen in a game yet; found in a code review.
- Drive lanes inside bus stations are now drawn at the width and surface the map gives them, so they may look narrower than before. In return, bridges, road heights and road paint near bus stations should no longer depend on the order the game happened to build the area in. Not a full fix: the station yard itself can still differ between loads.
- With road grading on (the default), the saved road plans of a tunnel that passes under a bus station (the ones shared in multiplayer and in downloaded areas) should no longer depend on whether the station was built before the tunnel. Not a full fix: the tunnel's own model near a station can still differ between loads. Not seen in a game yet; found in a code review. Where a station's yard was levelled over a tunnel, the tunnel's roof may now show through the ground there.
- Rarely, the road heights near a bridge, planned while part of the map data read for it had failed, could be kept as complete; this should be less likely now, and affected roads may be planned again once after the update. Some rare differences at deck edges may remain. Not seen in a game yet; found in a code review.
- May fix tunnels, bridges or underpasses near the edge of a map-data cell going missing or ending up on the wrong road after a map-data download failed or was slow; that area is now made again once the data is available.
- May fix flat sea-level ground near the poles staying after a polar elevation file failed to download; it is now fetched again on a later visit.
- Map-data pages from the French road service that come back malformed are now rejected instead of being saved as an empty area, and a page that fails once but succeeds on retry no longer marks the area as incomplete; this may reduce missing roads in France on slow connections.
- Roads that OpenStreetMap still marks as under construction (or only proposed) near a railway should now be left out as intended, instead of being drawn as finished roads; a road still tagged construction in OpenStreetMap may be left out even if it is already open. Areas already built may keep the old look until they are rebuilt. Checked on one area by comparing the map data, not seen in a game yet; hard to confirm everywhere.
- Railway level crossings, overhead line masts (with catenary switched on) and German signposts that OpenStreetMap maps should now also appear in busy road areas where a motorway or main road changes its number of lanes; such areas lost them before. Roads and railways near them are built again once after the update. Not seen in a game yet; found in a code review.
- **Dense railway tiles whose lean track collider splits into extra parts should no longer build full-detail track collision.** When a tile's railway collision mesh split past 65,535 vertices into `railcol2` or `railcol3`, those overflow parts were created with visible-mesh collision and could leave the drawn `rail` meshes colliding when `railcol` itself was absent. All split railway collider parts now use `Collision Mesh` and keep the drawn track meshes visual-only. Covered by mod unit tests; not confirmed in the game yet.
- The satellite view of the world map should now refresh once after the aerial photo sources change (for example when a new regional source is added), instead of keeping the older photos it had saved, and its credits should name the photo providers it actually shows, also with generated ground on. Not yet tried in a game; found in a code review.
- Engine patches (Linux): when a patch does not fit a game build, its status line should now give a readable reason instead of possibly garbled text, and the faster terrain block swaps patch should say "half applied" instead of "installed" when one of its parts could not be patched, so the launcher, the mod and the performance telemetry report the same state. On Windows that patch should say "not applied" instead of stopping without a word when the game's memory cannot be read.
- Linux launcher: when it starts the game itself, the game should now get exactly one engine patch library (the one the launcher checked; none with `--no-gcpatch`), even when the environment or Steam's launch options name another copy (such as the old line from tools/gcpatch/README). Known limits: game options after `%command%` are still split at spaces (a quoted folder with spaces breaks), a single-quoted `$ORIGIN` in a launch option's `LD_PRELOAD` is expanded on the launcher's own start, and when the start goes through Steam the launcher cannot remove a library that Steam's launch options preload.

### Behind the scenes
- Road and lane data cached by earlier versions is rebuilt once after this update, and road and lane data from earlier versions should no longer be mixed with the new data. Not seen in a game yet; found in a code review.
- Road tunnels under or beside an airport runway: roads saved by earlier versions may show a small step at the tunnel mouth until the weekly map data refresh makes them again; roads shared by a multiplayer player still on an earlier version can show it too. Areas built fresh by this version should not. Where the graded airport ground sits lower than the land around it, a tunnel under or beside a runway may also show its roof or a gap at a portal; this may affect a few dozen places. Not seen in a game yet.
- Several parts of the world server and the mod now do less work for the same result (thanks wyo-backroads): the road-piece load order, sign placement context, sidewalk frontage checks, closed tile shells, distant building detail meshes, the tree and parked-car updates, the in-game profile sample and the texture installer. The sign placement context, sidewalk frontage checks, closed tile shells and distant building detail meshes are checked against the old code on generated cases and give the same output there; the other parts are not compared that way. The world server's helper processes may also free their cached photos and map inputs when memory runs low. How much time this saves in a game is not yet measured.
- A diagnostic that is only active under BNGE_JOBTRACE should now report when road data that was incomplete is reused for a later result. It changes nothing in the world.

### Known issues
- Far terrain: after a teleport or rebase, old far tiles may stay loaded under the full-resolution terrain for a while. This release does not change that; it is being worked on.

## 1.11.3 beta (2026-12-09)

**TLDR: which file do I need?**

| Your system | Download (direct) | Then |
|---|---|---|
| Windows PC | [BeamNG.Earth-1.11.3-beta.exe](https://github.com/TecnaGamer/BeamNG.Earth/releases/download/v1.11.3-beta/BeamNG.Earth-1.11.3-beta.exe) | Start Steam, double-click it (if Windows warns: More info, then Run anyway), keep the console window open. |
| Linux PC or Steam Deck (Desktop Mode) | [BeamNG.Earth-1.11.3-beta-x86_64.AppImage](https://github.com/TecnaGamer/BeamNG.Earth/releases/download/v1.11.3-beta/BeamNG.Earth-1.11.3-beta-x86_64.AppImage) | Start Steam, make it executable (`chmod +x`), run it. |
| Hosting a BeamMP server | [BeamNG.Earth-BeamMP-Server-1.11.3-beta.zip](https://github.com/TecnaGamer/BeamNG.Earth/releases/download/v1.11.3-beta/BeamNG.Earth-BeamMP-Server-1.11.3-beta.zip) | Unzip into your server and add BeamMP's own server program from their releases. |

Not sure? Windows: the `.exe`. Linux or Steam Deck: the `.AppImage`. Then in the game: Freeroam, pick the **BeamNG.Earth**
level. Step by step: [Install and play](https://github.com/TecnaGamer/BeamNG.Earth#install-and-play).
Help: [discord.gg/tgf](https://discord.gg/tgf) (#beamng-earth). All files: [the release page](https://github.com/TecnaGamer/BeamNG.Earth/releases/tag/v1.11.3-beta).

Works with BeamNG.drive 0.40.6 (tested on 0.40.6.0.312033 with tools/compat_check.py).

### Added
- Off-by-default internal server switch `BNGE_SHORT_CLIMB` that should cut road-tile CPU where map data stays incomplete: a road tile that keeps coming back incomplete in the very same way is retried every 2 minutes instead of after shorter waits. Not tested in game yet; it changes when such a tile is retried, never what it builds.
- Off-by-default setting `propDistance` (`normal`, `far`, `farther`) that should draw small props such as shrubs, doors, street furniture, signs and lamps from farther away. It is not on the settings page or in any quality preset, and the default (`normal`) is meant to leave drawing as before. Frame-rate and memory effects have not been measured in game.

### Fixed
- Revamped roads (preview): should reduce missing motorway surface beside some exits and lane changes. Not a full fix; some gaps remain.
- Roads next to places with incomplete map data should stop re-sending and reloading the same road surface every couple of minutes, which could cause small hitches there.
- **Trees should no longer stay standing on roads that were widened by a later update.** Saved tree cells did not change when the road data or road width rules changed, so trees kept against an older, narrower road could stand in its new lanes or sidewalks. The saved tree cells are now tied to the road data, width rules and settings they were built from, and a cell built while some map data or terrain could not be read is no longer saved. All saved tree cells are rebuilt once after this update, so the first visit to a place you already know may load trees a little more slowly.

### Behind the scenes
- **Job trace (internal diagnostic tool, off by default).** Setting `BNGE_JOBTRACE` to an absolute folder makes the world server write a trace of its build jobs there, used to measure where world generation time goes. Nothing is traced or written unless it is set, and it does not change what is built.

## 1.11.2 beta (2026-12-06)

**TLDR: which file do I need?**

| Your system | Download (direct) | Then |
|---|---|---|
| Windows PC | [BeamNG.Earth-1.11.2-beta.exe](https://github.com/TecnaGamer/BeamNG.Earth/releases/download/v1.11.2-beta/BeamNG.Earth-1.11.2-beta.exe) | Start Steam, double-click it (if Windows warns: More info, then Run anyway), keep the console window open. |
| Linux PC or Steam Deck (Desktop Mode) | [BeamNG.Earth-1.11.2-beta-x86_64.AppImage](https://github.com/TecnaGamer/BeamNG.Earth/releases/download/v1.11.2-beta/BeamNG.Earth-1.11.2-beta-x86_64.AppImage) | Start Steam, make it executable (`chmod +x`), run it. |
| Hosting a BeamMP server | [BeamNG.Earth-BeamMP-Server-1.11.2-beta.zip](https://github.com/TecnaGamer/BeamNG.Earth/releases/download/v1.11.2-beta/BeamNG.Earth-BeamMP-Server-1.11.2-beta.zip) | Unzip into your server and add BeamMP's own server program from their releases. |

Not sure? Windows: the `.exe`. Linux or Steam Deck: the `.AppImage`. Then in the game: Freeroam, pick the **BeamNG.Earth**
level. Step by step: [Install and play](https://github.com/TecnaGamer/BeamNG.Earth#install-and-play).
Help: [discord.gg/tgf](https://discord.gg/tgf) (#beamng-earth). All files: [the release page](https://github.com/TecnaGamer/BeamNG.Earth/releases/tag/v1.11.2-beta).

Works with BeamNG.drive 0.40.6 (tested on 0.40.6.0.312033 with tools/compat_check.py).

### Improved
- **Wet roads should no longer turn green, yellow or red on pale roads.** The wet-weather darkening of the ground used a strength that the game adds to the road colour in a way that shifted pale roads' hue; it is now much weaker, so wet roads should darken without changing colour. Pale concrete now looks only slightly darker when wet (the rest of the wet look comes from its shine). Not confirmed in the game yet; the dry roads are unchanged (some dry roads may still look greenish: a separate issue).
- **The Live air traffic switch should be easier to turn on.** The first click used to replace the switch with the consent box, so it looked like the switch did nothing. The switch now stays visible with the consent text below it, and a "Starting..." note shows after you turn it on until the first aircraft data arrives (up to 10 seconds). The consent text and what is sent are unchanged. Not confirmed in the game yet: please report any layout or controller problem on the Add-ons/Settings page.
- **GPS route requests have a size limit (16 MiB).** A route answer from the routing service that is larger than that is now treated as a failed route instead of being read in full. Typical routes, including a New York to Los Angeles drive (about 2 MB), are far below it. If a very long multi-stop trip now fails to route, please report it.
- **Dry roads on grass-green or gray-green aerial photos should look less green.** The road colour taken from the aerial photo is now held to a margin around a neutral gray-green cast on paved and concrete roads, so roads in photos with a green cast should show less of it. Not confirmed in the game yet; some roads may still look greenish, so please report examples with the place.
- **Guardrails should stand across a bridge deck's lanes less often.** On stacked decks a rail belonging to one deck could take another deck's height and stand across its lanes; each deck and median rail is now tested against every deck at its own level. Not confirmed in the game yet; very shallow crossings (under about 14 degrees), ground-level crossings and shoulder flares are not covered.
- **Overcast and thunderstorm weather may look brighter by day.** The Overcast, Rain and Thunderstorm presets (and a real overcast sky) could make the daytime world look almost as dark as dusk, or close to night in a storm, because several of our own dimming steps stacked on top of the game's own cloud shading. By day the camera's exposure now makes up for part of the light the clouds take (the "Storm light" setting), and the extra dimming of the sun and the dark haze are milder. How much of this applies follows the sun's height above the horizon (the sun the sky is actually drawing, with the place's own time zone), so it fades out around dusk and does not apply at night. Overcast days may look closer to the brightness of a clear day, only greyer and with softer shadows; a thunderstorm should still look darker and stormy, but no longer near black. Not confirmed in the game yet, nor in every place or time of day, and a dark overcast winter sun (low in the sky) may still look dim. Please report a sky that is still too dark or now too bright, with the place and time.
- **The map's day/night badge and the air traffic night fallback may now follow the local sun more closely** when no time zone is set (they used the clock as if it were UTC). Not confirmed in the game yet.

### Fixed
- **Reloading the mod (Ctrl+L), turning weather off, or opening the 3D map in a storm should no longer dim the sky a second time or overwrite a lighting value you changed yourself.** The weather lighting is only put back when it is still the value the mod wrote. Covered by mod unit tests; not confirmed in the game yet.

### Known issues
- The first visit to a place after updating may take longer than usual: as with every release, saved places are re-checked once after updating, so some terrain tiles may be rebuilt (the server log may say "built by other code" until they are). Places you visit again afterwards should load as before.

## 1.11.1 beta (2026-12-05)

**TLDR: which file do I need?**

| Your system | Download (direct) | Then |
|---|---|---|
| Windows PC | [BeamNG.Earth-1.11.1-beta.exe](https://github.com/TecnaGamer/BeamNG.Earth/releases/download/v1.11.1-beta/BeamNG.Earth-1.11.1-beta.exe) | Start Steam, double-click it (if Windows warns: More info, then Run anyway), keep the console window open. |
| Linux PC or Steam Deck (Desktop Mode) | [BeamNG.Earth-1.11.1-beta-x86_64.AppImage](https://github.com/TecnaGamer/BeamNG.Earth/releases/download/v1.11.1-beta/BeamNG.Earth-1.11.1-beta-x86_64.AppImage) | Start Steam, make it executable (`chmod +x`), run it. |
| Hosting a BeamMP server | [BeamNG.Earth-BeamMP-Server-1.11.1-beta.zip](https://github.com/TecnaGamer/BeamNG.Earth/releases/download/v1.11.1-beta/BeamNG.Earth-BeamMP-Server-1.11.1-beta.zip) | Unzip into your server and add BeamMP's own server program from their releases. |

Not sure? Windows: the `.exe`. Linux or Steam Deck: the `.AppImage`. Then in the game: Freeroam, pick the **BeamNG.Earth**
level. Step by step: [Install and play](https://github.com/TecnaGamer/BeamNG.Earth#install-and-play).
Help: [discord.gg/tgf](https://discord.gg/tgf) (#beamng-earth). All files: [the release page](https://github.com/TecnaGamer/BeamNG.Earth/releases/tag/v1.11.1-beta).

Works with BeamNG.drive 0.40.6 (tested on 0.40.6.0.312033 with tools/compat_check.py).

### Improved
- **Loading may get stuck less often at 94-97 %.** When the first road tiles around you came back incomplete, their rebuilds could wait behind long background jobs and hold up the tiles the game was still missing. Those rebuilds now run in the same pool as the first build, so this should happen less often. The rebuilt tiles are the same as before; a rebuild after an incomplete result may use a little more CPU on slow PCs. For bug reports, `BNGE_LIVE_LATE=1` restores the 1.11.0 behaviour.
- **Bridges ahead of you may appear sooner.** The road tile of a bridge on the path you are predicted to drive within about 30 seconds is now started before older queued road tiles, so a bridge may be ready sooner when you reach it at speed. It only changes the order tiles are built in, not what is built, and it stays off while a world swap or teleport is being prepared. Not confirmed in the game yet: please report a bridge that still pops in late or stops you at its end. `BNGE_BRIDGE_LANE=0` turns it off.
- **Reduced the chance of the GPS arrows jumping to the wrong stretch of a new route** (for example the way back on a hairpin): the route progress is now reset when a new route arrives. Covered by mod unit tests; not confirmed in the game yet.
- **Linux launcher:** a source checkout whose built engine-patch library is older than its C sources now prints a "Problem:" line telling you to run `sh tools/gcpatch/build.sh`, so a stale build is not mistaken for a broken patch.

### Behind the scenes
- **Deck guard diagnostics.** The bridge-deck guard in the mod now writes info lines to the game log when it brakes, when a deck tile arrives, when you leave a deck, when it cannot hold you and when it sees a silent fall (a few per second at most, no coordinates), so reports of cars falling through bridges can say what the guard did. They are logged only and do not change what the guard does.
- **Reduced the chance of a "[NO-MATERIAL]" line in compat_check on BeamNG 0.40.6:** the prewarm no longer asks for the road mesh's draw-order prefixes as if they were materials. No visual change in the game.
- **Docs:** the README no longer lists the retired "Road surface from aerial photos" setting, TELEMETRY.md lists the ground setting the setup report carries (`groundSource`), and the contributor docs (CONTRIBUTING.md, docs/AI_AGENT_GUIDE.md) have exact CI and test commands.
- **For people building from source:** `BNGE_LIVE_LATE`, `BNGE_LATE_PROCS`, `BNGE_ROAD_SLOTS` and `BNGE_BRIDGE_LANE` only choose where or when a build runs, so setting them no longer discards saved terrain.

### Known issues
- First visits can be much slower than in 1.10.1, and Pre-cache can look stuck. Our prebuilt tiles are being rebuilt for this version; until then the world server builds places from the original sources (the server log says "built by other code"). Restarting the world server after the rebuild may help. In some regions the elevation data is not yet set up for reuse, so each start of the world server builds the area again. We are working on both and cannot give a date yet.

## 1.11.0 beta (2026-12-04)

**TLDR: which file do I need?**

| Your system | Download (direct) | Then |
|---|---|---|
| Windows PC | [BeamNG.Earth-1.11.0-beta.exe](https://github.com/TecnaGamer/BeamNG.Earth/releases/download/v1.11.0-beta/BeamNG.Earth-1.11.0-beta.exe) | Start Steam, double-click it (if Windows warns: More info, then Run anyway), keep the console window open. |
| Linux PC or Steam Deck (Desktop Mode) | [BeamNG.Earth-1.11.0-beta-x86_64.AppImage](https://github.com/TecnaGamer/BeamNG.Earth/releases/download/v1.11.0-beta/BeamNG.Earth-1.11.0-beta-x86_64.AppImage) | Start Steam, make it executable (`chmod +x`), run it. |
| Hosting a BeamMP server | [BeamNG.Earth-BeamMP-Server-1.11.0-beta.zip](https://github.com/TecnaGamer/BeamNG.Earth/releases/download/v1.11.0-beta/BeamNG.Earth-BeamMP-Server-1.11.0-beta.zip) | Unzip into your server and add BeamMP's own server program from their releases. |

Not sure? Windows: the `.exe`. Linux or Steam Deck: the `.AppImage`. Then in the game: Freeroam, pick the **BeamNG.Earth**
level. Step by step: [Install and play](https://github.com/TecnaGamer/BeamNG.Earth#install-and-play).
Help: [discord.gg/tgf](https://discord.gg/tgf) (#beamng-earth). All files: [the release page](https://github.com/TecnaGamer/BeamNG.Earth/releases/tag/v1.11.0-beta).

> **Join the TGForever Discord, [discord.gg/tgf](https://discord.gg/tgf), to chat, get help, report bugs or help
> develop the mod.** For help, that includes multiplayer:
> BeamNG.Earth isn't like a normal BeamNG mod (it runs its own app next to the game), so if something isn't working
> with BeamMP, it's almost certainly a BeamNG.Earth problem, not a BeamMP one. Please don't contact the BeamMP team or
> open BeamMP support tickets about it. BeamNG.Earth servers are hidden from players who don't run BeamNG.Earth
> (BeamMP can't install it for them: it needs its own app), so they only show in the BeamNG.Earth tab of BeamMP's
> server browser.

Works with BeamNG.drive 0.40.6 (tested on 0.40.6.0.312033 with tools/compat_check.py).

> **BeamMP server hosts: please update your server's BeamNG.Earth files** (the Host package or the Docker image of this
> release). The BeamMP server program itself is no longer inside our host bundles: get it from BeamMP's own releases.
> `G.WEATHER` now also takes the new presets and `real-host` (everyone gets the live weather where the longest-joined
> player is); `real` stays the default.

> **New defaults: several Experimental features are now ON.** Road signs, Guard rails at drops, Rock faces in deep road
> cuts, Winter, Wet roads (server), the new puddle look, Leaf cycle, Local snow and Local road state
> are on for everyone, including players who had them off before (the update turns them on once; an "off" you choose
> afterwards is kept). They are still being tested and may look wrong in places. Turn any of them off under Settings,
> Experimental or Weather (Experimental ones apply after Restart world server).

### Known issues
- On a first visit at high speed, a bridge deck can still be missing when you reach it; the bridge guard may not catch it.
- First visits, and cold NYC-scale areas, load slowly. The prebuilt tile server may be unreachable at times, so areas then
  build from the original sources (slower). The first visit to each place after this update builds it again (see Changed).
- **Widened entrances**, **Grouped level crossings** and **Rounded railway curves** stay Experimental (off); turning them on
  by default is planned for 1.11.1. **Traffic through tunnels**, **New puddles (server)** and **Show the older world while
  rebuilding** stay off too (not proven yet).
- Loading can stall at 94-97 % for some players while the server rebuilds cells from the original sources. Restarting the
  world server may help; a fix is planned for 1.11.1.
- Windows Smart App Control or SmartScreen may block or warn about the .exe. We aim to sign the release .exe (Azure Artifact
  Signing), which should stop that, but that is not confirmed for every PC; if it is blocked, please tell us in Discord.
- **Revamped roads** stays an opt-in Preview (Experimental, off): not ready, and some places look worse with it on.
- **Dynamic cliffs** (by Austint30) are included but hidden and off unless the world server is started with `BNE_CLIFFS=on`.

### Added
- **Stops on a GPS route** (GitHub #935, #886): on the 2D and 3D maps, right-click **Add stop here** (once a destination is set;
  or **+ Stop** on a search result on the 2D map) to add up to 10 stops on the way, such as a charging stop. The GPS box lists them in
  order, and you can reorder, remove or clear them. The GPS takes you to each stop in turn, the same way it takes you
  to a destination: the route, distance, time, Pre-cache route and Autodrive cover the way to the next stop, and when
  you arrive the next one is planned (Autodrive should stop at each stop; turn it on again to go on). The 3D map shows each
  stop as a numbered amber pin. A destination you set on either map keeps the stops; the radial menu's **Nearest station** replaces the destination and empties the stops, and **Clear stops** drops the stops but keeps the destination. Stops are new and have
  only been tested by unit tests so far: Autodrive should stop at each one, but that is not confirmed in the game, so
  please report it if the car drives past a stop or the GPS takes a wrong way after one.
- **Autodrive** brakes for red and yellow lights (on); opt-in switches on the World page brake it for obstacles and let
  it pass, and a separate one lets it pass through a clear opposing lane (it may cross solid lines). It also recovers into a
  legal lane better. GPS **Avoid highways** (routes via FOSSGIS's Valhalla; off by default), and a route set before joining
  BeamMP now survives the join.
- **Road signs and markings**: new signs for Sweden and Bulgaria (thanks Mob1K7105), Polish markings (Vivnix) and Hong Kong
  markings, more manholes that match the stock decal (S-moreo), Germany's bridge decks from measured heights (Henner4746,
  zolaski333), swissTLM3D as a Swiss road source (Rayenajlani001) and vineyard rows that follow slopes (Tachy).
- **Main menu tile** for BeamNG.Earth (Settings, Interface; on by default).
- **New settings**: **Ground shadows** (Graphics; on, off in the Low and Medium presets), **Buses at bus stations** (on),
  and **Wind sound** (Weather page; Generated or Recorded). The Low and Medium presets now also set the plume detail,
  ground shadows and cliff detail.
- New community guide: running on macOS with CrossOver (docs only; not tested by us; thanks Deniall).
- **The 2D map pauses the game** while it is open and lets it run again when you close it, like the game's own map
  (Settings, Interface: "Pause the game while the map is open", on by default). It never pauses in a BeamMP session,
  where it would stop every car on your screen, and a game you had paused yourself stays paused.
- **Power plants** (based on devo343's Earth Power Plants add-on, built in with their permission): cooling towers
  that the map has are now drawn as real hyperbolic towers (open at the top) instead of plain round blocks, and
  mapped chimneys as tall tapered stacks, banded red and white at the top on the tall ones. A new **Power plants**
  setting (on by default; it should cost little frame time, and the Low and Medium presets, the Steam Deck's, use
  the lightest plume detail) adds steam plumes over the real coal, nuclear, gas, oil, biomass and geothermal
  plants within about 25 miles, drifting and bending with the live wind and growing longer in cold, damp air; red
  aviation lights on their towers at night; and a generic plant (towers, chimneys, halls) where the map has the
  plant's place but none of its buildings. The world map has a **Power plants** layer (an icon by fuel, faded when
  closed; click one to set the GPS).
- **Mod compatibility**: other mods now get more of the map data a stock map gives them. The level's police
  vehicles (`police.vehGroup.json`) and info.json's region and country follow the region you are in, so the game's
  police and traffic pick cars of that region. Buildings sit in a `Buildings` group as on the stock maps. The
  modding API 1.12 adds a notice when the streamed world changes (`onBeamNGEarthContentChanged`), the buildings
  loaded round a point, the towns round a point and whether the collision round a point is in (docs/ADDONS.md).
  The AI road graph is no longer applied again when it has not changed, which should reduce the hitches and the
  reloads that mods listening for it went through.
- **Mod compatibility: the ground and the moving origin**: mods that ask the game where the ground is
  (`core_terrain.getTerrainHeight`, `be:getSurfaceHeightBelow`) now get the land you see past the terrain block round
  you, instead of one height for everywhere, which should stop things a mod places far away (a weather mod's storms)
  from sinking into the ground. The modding API 1.13 adds the ground's height at any point (`groundHeight`) and a way to
  carry positions a mod keeps across a rebase or a teleport (`fromOldFrame`); `onBeamNGEarthRebased` now says how far
  the origin moved (docs/ADDONS.md). Prop "vehicles" of other mods (debris, cones) are no longer treated as parked
  player cars, so they should no longer be taken out and spawned again far away, or get the collision building a
  player car gets.
- **Live air traffic** (off by default; Settings, Air traffic): the real aircraft around you from live ADS-B data,
  built in from devo343's Live Air Traffic add-on (no separate window or program to run). Aircraft models with airline
  colours, lights, contrails that follow the real weather, engine sounds, labels, a follow camera and a seat view, and
  the aircraft on the 2D and 3D maps (click one to set the GPS). Turning it on first says what is sent and to whom:
  only your approximate area, about every 15 seconds while you are in the world. Labels are off by default
  (Ctrl+Alt+K turns them on: the nearest few aircraft and the one you look at, never parked ones). If devo343's own
  Live Air Traffic add-on is still on, a notice offers to switch it off (otherwise every aircraft shows twice). Keys:
  Ctrl+Alt+A on / off, Ctrl+Alt+K labels, Ctrl+Alt+C contrails, Ctrl+Alt+I what is that plane, Ctrl+Alt+S sounds,
  Ctrl+Alt+F follow.
- **Weather controls**: a Weather page in the BeamNG.Earth settings and a Weather ring in the radial menu. Real
  weather, one of 15 presets (Clear, Few clouds, Cloudy, Overcast, Drizzle, Rain, Heavy rain, Thunderstorm, Fog, Light
  snow, Snow, Blizzard, Sleet, Freezing rain, Hail shower) or Off (the game's own Time & Weather controls; while on Real weather, changing the weather in that menu should switch to Off by itself and the Weather page then shows Off, but not from a preset; choose Real weather or a preset to go back); intensity,
  how fast the weather changes, rain and snow on or off, rain visibility, the real clouds, fog, wind and rain each on
  or off, and a limit on how thick fog can get.
- **Traffic in bad weather**: AI traffic turns its headlights on in rain, snow and fog and drives a little slower
  (slow enough to stop within the visible distance in thick fog); street lamps come on earlier under a dark stormy sky.
- **Revamped roads (Preview; Experimental, off by default; Experimental page, then Restart world server)**: one switch for the
  road revamp, which is still in progress, so some places may look worse than with it off. It builds lane and width changes
  by the road's speed, wide rounded cut and fill slopes, bridge decks that aim to follow the road's curve and bank, and highways as
  one continuous road surface, and it changes how footbridges, abandoned railways, level crossings and racetracks are
  built. Road surface overlay and New sidewalks have their own switches and are not part of it. Places you visited before are built again once. Please report places that look wrong.
- **Road surface overlay (Experimental, off by default)**: a second surface layer on roads with patches, wear and blended
  edges, and markings just above the asphalt. It is still being worked on and in some places the roads may sit below the ground.
- **New sidewalks (Experimental, off by default)**: town sidewalks built as one joined surface per block, with kerbs that
  should meet at corners and sidewalks that aim to reach the buildings. It is still being worked on, and some kerbs may have small steps.
- **Roads follow the land (Experimental, off by default)**: paved and cobbled roads below motorway and trunk class keep more of the real hills and dips of the ground under
  them instead of being smoothed flat (dirt roads and tracks keep their profiles), which should work best where the elevation comes from lidar; on the coarser global
  elevation roads may get bumpier. Motorways and trunk roads should be unchanged.
- **New puddles (server) (Experimental, off by default)**: the world server sends the last day of real rain. This only sends the rain history: the mod uses it only when
  **New puddle look** on the Weather page is also on (New puddle look is on by default, New puddles (server) stays off
  by default because it changes the key of the prebuilt shared world data), and then you should arrive after a
  wet morning to puddles (see New puddle look below).
- **Winter (Experimental, on by default, can be switched off; Experimental page, then Restart world server): snowy streets.** Winter is still
  being tested: with it on, the snow, the bare trees and the roads' grip should follow the real weather, but some places
  may show too little or too much snow, and the world server downloads more weather data while it is on. Turn it off on
  the Experimental page if it costs you frame rate. With Winter on, streets look like their real winter state by road class:
  main roads plowed and salted to wet black lanes with slush along their edges, side streets packed white with grey
  wheel tracks, road markings fading under the snow, snowbanks along plowed roads that grow with each storm and go
  grey with dirt over the days after (never across junctions, crossings or bridges), sidewalks shovelled on main
  streets and some residential frontages and trampled or covered elsewhere, and white bridge decks.
- **Local road state (Experimental, on by default, needs Winter).** The snow on road markings, bridge decks, sidewalks and
  snowbanks is worked out for every stretch of road round you (about 250 m) by its own height and slope, so a mountain
  road can be white above the snowline and bare below it in the same view. A change rolls through the area a few
  stretches at a time instead of switching the whole map at once, and wet sidewalks and markings darken stretch by
  stretch as well.
- **Local snow (Experimental, on by default, needs Winter).** The snow on the ground is worked out for every area round you by
  height and slope, from that area's own weather and NOAA's daily satellite snow map: mountains are white above
  their real snowline (lower on slopes facing away from the sun once the snow starts melting), valleys and mild
  places stay bare unless it really snowed there, and high peaks keep their old snow through dry spells.
- **Winter (Experimental): bare trees.** With Winter on, oaks, beeches, birches, aspens and poplars lose their leaves
  tree by tree as winter comes (by the date and the latitude) and show their bare twigs near and far; some oaks and
  young beeches keep their dead brown leaves, as they do in real woods. Evergreens stay green. Each tree has one
  look at every distance (bare, autumn-coloured or green), and towns in hot deserts (such as Phoenix) and the tropics
  keep most of their trees green through the winter. Reduced the bare trees' popping between their detail levels:
  their twigs keep the same density from near to far, so a crown no longer thins out and then turns into a dark solid
  mass at a distance.
- **Leaf cycle (Experimental, on by default, with Winter).** Broadleaf trees follow the real date at the place: in autumn they colour
  and lose their leaves over several weeks, one tree at a time, and in spring they leaf out the same way. The dates
  follow the latitude, the height and the climate (maritime places keep their leaves longer, the far north loses them
  sooner).
- **BeamMP**: `G.WEATHER` takes the new presets and `real-host` (everyone gets the live weather where the
  longest-joined player is). `real` (each player's own weather) stays the default.
- **Lightning and thunder** in thunderstorms (the real ones where the weather data has them, and the Thunderstorm and
  Hail presets): flashes, bolts, and the thunder after the flash by the distance (about 5 seconds per mile). Players
  with the same weather in multiplayer see the same strikes, and a strike very close is heard at once. The rain and
  the thunder are generated by our own synthesiser, six variations per kind of thunder; the Weather page's Thunder
  sound switches to a Recorded set made from CC0 field recordings. Thunder and rain follow the game's Environment
  volume slider. Distant thunder plays at its own recorded level over the rain instead of being turned down a second
  time (rumbles a few miles away up to about 13 dB louder than in the first test builds).
- **Storm light**: under a thick cloud deck, in rain and in thunderstorms the day gets darker and the sun loses its
  sharp shadows; storm haze is a darker slate grey instead of a bright milky white.
- **Rain streaks** (off by default, on the Weather page): streaks of falling rain around you, lit by the sun, headlights and street lamps, leaning in the wind
  and as you drive, so rain shows by day and in the distance.
- **Wet look**: sidewalks, markings, bridges and buildings get darker and glossier in rain and dry slowly after it (with
  the winter road conditions on, the wetter of the road condition and the rain you see). City streets get darker too,
  with the sky shining on them further away, also while you stand still in the rain.
- **Puddles**: in rain, water collects in the low points of roads, along the kerbs and in the wheel ruts of worn
  roads: mirror-like water that reflects the sky and the street. They grow as it keeps raining and shrink as the road
  dries.
- **New puddle look (Experimental, Weather page, on by default, can be switched off)**: puddles that look like still water mirroring the grey
  sky (dark at night), wet streets that reflect an overcast sky rather than a sunny one, and puddles that fill by how much it has rained: a drizzle only
  wets the road, an hour of heavy rain fills them, and the deep ones stay for hours after. The roads' wetness and grip
  follow the same water, the same on every computer; in multiplayer with the host's real weather everyone sees the
  same puddles, also players who join later. No water film on the road in tunnels and under bridges. With **New
  puddles (server)** on the Experimental page, the world server sends the last day of real rain, so you arrive after
  a wet morning to puddles.
- **Wet roads**: roads lose grip in the rain you see, also with the winter road conditions off: a little when damp,
  more when wet (stopping from 50 mph takes about 129 ft instead of 108 ft), and they stay slippery while they dry.
  At speed, deep water in the puddles and the water on the road in heavy rain can make the tyres aquaplane (in deep
  water from about 60 mph with typical tyre pressures, earlier with soft tyres). Traffic drives a little more
  carefully on wet roads. A "Wet roads" switch on the Weather page turns it off.
- **Rain sounds**: light, steady and heavy rain by the rain's strength, muffled under roofs and bridges and in tunnels,
  and rain drumming on the roof in the driver's view. The Generated rain (the Weather page's Rain sound) is made drop
  by drop by our own physical model of rain: light rain is a sparse patter, heavy rain a dense roar, and the car's
  roof heard from inside is its own muffled drumming.
- **Weather sounds: Live** (experimental, on the Weather page; Pre-recorded stays the default): the BeamNG.Earth app
  makes the thunder as you hear it and plays it through your default audio device at the game's volume. Nearby
  strikes are made fresh for each strike (with the Recorded thunder, every strike); distant thunder, and any strike
  the app couldn't make in time, plays from the pre-recorded set. With either Rain sound the app makes the rain too
  (the Generated rain outdoors, under shelters and inside the car; the Recorded rain from its recordings). If
  the live sound can't start or stops, the pre-recorded sounds come back by themselves, and the page says why.
- Each of these can be switched off on the Weather page.

### Fixed
- The terrain prefill should no longer stop when a mod zip in your mods folder has an odd file name or is damaged.
  While a zip like that is in your mods folder, the ground textures a mod could replace should be left to the game.
- The Add-ons page should no longer go blank when an installed mod's zip is damaged, and a damaged download should
  be rejected and deleted like any other bad download.
- Far terrain photos should no longer depend on when gas-station and bus-yard pads were published: a far tile
  painted before a station's roads finished should no longer be kept and shown again on later visits (its winter snow
  plowing included). Some near far tiles may be painted once more on the next visit.
- The developer tool `tools/tunnelscan.py` should no longer stop with an error when a tunnel section was built in two map
  cells (it now orders them the same way every time). Not something a player sees in the game.
- **World server memory while the far field loads** (the server could pass its own Max RAM by several GB while a
  whole far field was built): the extra far-tile processes of a loading burst are now counted at the size they grow
  to (about 1.4 GB each) before they start. When the server stays over its limit, the burst is stopped first: its
  processes finish the tiles they have and exit, and no other processes are replaced until they are gone. While the
  server is over its limit, the background work (far tiles and far buildings) takes one job at a time;
  the terrain and roads around the car are not held back. With a server-cores setting chosen, the far-tile
  processes are also capped at two per core. This should lower the memory peaks; the far field may load more
  slowly while memory is short. A worker process started just as the server was closed should now leave one line
  in the log instead of an "Access is denied" traceback, and the road-tile line says "GB of RAM" for the PC's
  memory.
- **Black cars and ground above the atmosphere (the 3D map from orbit)** on Linux: this should help in some cases; it
  is not confirmed to fix it. The game can keep an old compiled copy of the sky shader the launcher patches. When the
  launcher starts the native Linux game itself, it now adds `-noLoadShaderCache`, which in one test (one PC, Vulkan)
  made the game compile its shaders for that start; loading took about 3 s longer there. Not tested: other maps, the
  Steam Deck, starts through Steam, the Windows build under Proton, Windows. When it adds the option, the launcher's
  "Shader cache" line says so; it does not check what the game did with it.
- On CPUs with performance and efficiency cores (Intel 12th gen and newer), the world server should no longer sit on
  the efficiency cores alone: by default (Auto) it is meant to take every efficiency core that fits in half of the CPU
  threads and at least one performance core (more only while its share is short, e.g. with few efficiency cores),
  while the game keeps at least four performance cores. That can leave the game fewer threads than before (on a 6
  performance + 8 efficiency core CPU: 10 of 20 instead of 13), and on some CPUs and settings Auto is the old split
  exactly. A new Performance setting, **World server CPU core type** (Auto, Performance cores, Efficiency cores
  first), chooses; Performance cores is meant to start the world server on performance cores only, where the game
  can spare them; otherwise (for example four or fewer performance cores and no core count picked) it falls back to
  Auto. A core count you pick is the most the world server takes, within the same limits. It is set once when the
  world server starts. Where the core types cannot be told apart for sure, the old split is used. On
  Windows, a world server that a CPU Sets rule (from Process Lasso, for example) places is left alone at its start,
  and under the new split the game is moved to its cores only when it has no CPU Sets of its own; the loading boosts
  still move the world server's processes as before. CPUs whose cores are all alike should split as before. We have
  no such CPU to test on: this was checked with simulated core layouts only, so it may not help on every machine.
- Roads and sea-floor profiles near bridges and tunnels should come out the same on every computer: the carriageway solver is intended to stop on an iteration cap instead of a clock, so a slow machine no longer plans different heights.
- Reduced the chance of frame-rate dips and of blurry far tiles: standing still with many trees waiting now spends a smaller
  slice of each frame on them (the full budget stays for teleports and loading), a far imagery texture is not assigned until
  a second after the server wrote it (the game sometimes refused a file that new), and after a slow far-field object the
  next one waits a few frames. Slow objects are now named in the performance log.
- Real weather wind: reduced the chance of the game's simple traffic cars being blown sideways much harder than the
  cars they imitate (the same wind moved a simple Covet about three times as far, a simple Midsize ten times as far
  as the real car). The wind our weather sets is now scaled for those cars, per model, so they stay in their lane
  more like a car you drive. A few models whose simple version already drifts like the real car are left alone.
- **Updating on Linux**: reduced the chance that the update button (in the game or at start) says "not a packaged
  BeamNG.Earth file" for an AppImage that was renamed or has no extension, or that the world server cannot tell which
  file is the AppImage; the message now names the file it saw and says what to do (an extracted AppImage and the Host
  zip cannot update themselves). The AppImage is now replaced in place after the checksum is checked, so you keep your
  own file name and get no second file (the file and its folder are checked first, and only GitHub's own hosts are
  followed), and the update's notes (`BeamNG.Earth-update*.json`) are kept in the BeamNG.Earth data folder instead of
  beside the file (old ones beside it are moved there). Windows keeps its notes beside the .exe.
- Wet look: reduced the chance of the game freezing for several seconds (over 10 s on the Steam Deck) when rain makes
  the roads wetter or drier. The tyres' skid marks are no longer darkened, the wet look is now applied one material a
  frame instead of a dozen, and the wetness no longer steps back and forth when a shower comes and goes.
- Reduced the chance of the wheels locking and the car spinning when you brake hard with ABS on snow and ice: the
  game's own ABS lost track of the car's speed on very slippery roads. On snow and ice it now works from the car's real
  speed and, on ice, keeps the tyres nearer their grip, for every car (Winter, Experimental). Your ABS setting stays as
  it is.
- Wet roads: grip now falls a little with speed (more if the wheels lock), the rear tyres aquaplane less in the track
  the front ones have cleared, and roads dry as fast as the weather shown allows: about an hour in summer sunshine,
  much longer on a cold, grey day or at night.
- Reduced the chance of a road staying wet for hours after a shower in the sunshine, or drying out on a humid night,
  with Winter (Experimental) on: a road now holds only the water its surface keeps once the rain has run off, and it
  dries by the sun, the wind and how dry the air is. A wet road that freezes at night now turns to black ice, as real
  roads do, instead of thick ice.
- Reduced the chance of heavy rain cutting grip twice: the wet-road grip already includes the water of ordinary rain,
  and aquaplaning on the water film now starts only above about 1 mm of water (rain heavier than about 10 mm an hour).
- Winter (Experimental): reduced lag and buildings briefly disappearing after a teleport or a weather update. A place
  with no snow on its roads no longer sends every road tile again, and a change of snow on the roads now sends only
  the road surfaces, not the buildings. A change in the snow state now re-renders only the distant ground it actually
  changes, instead of every distant tile.
- Wet roads: the whole road should no longer switch between wet and dry when you turn onto another kind of street.
  It now stays as wet as the wettest street nearby, and as the road dries over the hour the wet look fades over
  minutes instead of switching at once. After a teleport the road should no longer keep the last place's wetness:
  it shows the new place's at once.
- Reduced the chance of a red "NO MATERIAL" square on town sidewalks (the small asphalt-patch marks used a stock
  material the game could not find by name).
- Broadway Square and other red-brick squares in old brick towns (Baltimore, Boston) are drawn red brick more
  reliably, even when the aerial photo of the square is dim or mixed with cobbled street; mapped street lamps in
  squares and pedestrian areas, or mapped lower than 6 m, are now small pedestrian lamps instead of tall street posts.
- The 2D map's photo tiles could stay blurry (Sentinel-2 enlarged) with Generated ground on; the map now keeps using
  the sharp aerial photos where there are some.
- Winter and the leaf cycle (Experimental): reduced the stutters while the autumn and winter trees appear. Each tree
  colour is now saved once and used again at every place and on every day, so the game should no longer build the
  far tree pictures again after a teleport or when the leaf cycle starts.
- Reduced the chance of the game's terrain texture cache (`temp/art/terrainmaterialcache` in BeamNG's user folder)
  filling up with old ground photos: they now go with their session, and a one-time clean-up at the next start removes
  the ones earlier versions left behind (several GB on long-time test machines).
- Rain particles now stop above the cloud base. Rain audio no longer uses the particle emitter's name.
- Reduced the chance of rain or snow showing in tunnels, parking structures and under bridges: they now fade out there.
- Snow should now be visible: it used a texture made for the main menu that drew tiny dots; it now has its own flakes,
  sized by the temperature (big wet flakes near freezing, small dry ones in the cold), and stops at roofs.
- Light rain should be easier to see, and rain and snow thicken the air and turn the fog grey instead of the warm haze
  that made a rainstorm look like a sandstorm at sunrise.
- Reduced the chance of raindrops popping in and out at the edge of the rain around you, and of star-shaped splashes
  hanging in the air.
- Reduced the chance of rain staying on after switching the weather off, over the 3D map or in a mission.
- Reduced the chance of raindrops right in front of the camera showing as big white flakes.
- Reduced the frame rate drop in heavy rain and snow: the drops no longer collide with the world one by one (the rain
  still fades out under roofs and bridges and in tunnels).
- Reduced the chance of trees losing their leaves as you get closer (with Winter on): far trees showed summer green
  while the near ones had turned or gone bare.
- Reduced the chance of streets staying dry in a rain preset with Winter on where the real weather is dry.
- Reduced the chance of the world stopping loading with Revamped roads (Experimental) on: after driving a while, the
  ground ahead could fail to build again and again.
- Reduced the chance of snow from a previous place showing after a teleport (with Winter on): the snow on the ground
  now belongs to the place it was worked out for, a new place shows none until its own weather is in, and that comes
  within seconds instead of up to 5 minutes when the first try is busy.
- Reduced the chance of snow showing where it has not really snowed (with Winter on): mountains no longer turn white
  from their climate alone (mapped glaciers and ice stay), and the snow worked out for the heights above a place's own
  ground no longer whitens higher mountains in view.
- Reduced the chance of a saved area or route staying on "Queued" (GitHub #1573): pre-caching now uses the same
  fallbacks as driving does when a source is down (Overture's map tiles, Mapterhorn's elevation archives), and an
  area with items that failed now says why and when it tries again (after 2, 6 and 18 minutes) instead of waiting
  half an hour with no reason given. An area waiting for another one, or for the world around the car to load, says
  so too.
- Saved areas and routes finished on an older version are now checked again after an update, and whatever the new
  version no longer finds is downloaded again (a route pre-cached on 1.9.1 counted as done on 1.10, so driving it
  downloaded everything).
- "Build the world too" in France should now keep its world tiles: France's measured building heights (IGN BD TOPO)
  are now downloaded ahead with the area (they were refused), and one that cannot be had is tried again later
  without holding back the rest of the area.
- **Engine patches** should now apply on BeamNG.drive 0.40.6 too (on 0.40.6 they were off without a word), and the app now
  says when one is not applied. This should reduce the chance of Steam Deck GPU crashes and of collision-rebuild hitches
  on Windows (a grid-collider reload that took about 1.2 s now takes a few ms). Anonymous telemetry (if on) now also reports
  which patches applied (an `enginePatches` field in the setup report; the consent text is unchanged).
- Reduced the chance of brown or missing ground, of holes where the near and far ground meet, and of the world rebuilding
  the same failing piece over and over (road tiles and blocks that keep failing now back off instead of retrying every 3 s).
  A late piece of ground now shows "Next ground is still building" instead of a red warning.
- Reduced the chance of game controls staying blocked after closing the big map (thanks Madderose).
- Reduced the chance that one railway vertex lying on a road fails the whole road tile (only for players with **Grouped level
  crossings** on, an Experimental switch, off by default): the tile could fail and its roads be missing. Should happen less
  often; please report it if road tiles still go missing near railways.
- Reduced the chance of a **Pre-cache** stalling for minutes: a Mapterhorn elevation tile that cannot be read is now tried
  once per pass instead of being retried for minutes, so an area should finish sooner. An area that ends with unavailable
  tiles cannot be resumed from the map: delete it and Pre-cache it again to retry.
- On the big map, after you pick a search result the chips panel should no longer cover the GPS bar's buttons.

### Changed
- **Road signs**, **Guard rails at drops** and **Rock faces in deep road cuts** are now on by default (they were
  Experimental switches, off by default). They should add ordinary road signs where the road data implies them (Ukraine,
  Czechia, Poland and Germany so far), steel guard rails where the ground falls away beside paved country roads, and rock
  faces in deep road cuts. They are still being tested: you can switch each off again under Settings > Experimental, from
  the next world server restart. Settings saved by an earlier version had them off as the old default, so the update
  turns them on once for existing players too; an off you choose from now on is kept. Places you visited before may be
  built again once. They change no road plans, so the prebuilt shared world data should still be used.
- **Winter**, **Wet roads**, **Leaf cycle**, **Local snow**, **Local road state** (Experimental page) and **New puddle
  look** (Weather page) are now on by default too. They are still being tested: some places may show too little or too
  much snow, and the world server downloads more weather data with them on. Each can be switched off again (the
  Experimental ones from the next world server restart). As with the switches above, settings saved by an earlier
  version had them off as the old default, so the update turns them on once; an off you choose from now on is kept.
  They change no road plans and no shared world data keys. **New puddles (server)** stays off by default: it changes
  the key of the prebuilt shared world data, so turning it on makes the server build places itself.
- With the weather set to Off, the mod should do much less weather work each frame: the per-frame level lookups stop once the
  active effects have finished winding down (the fog work, 4 times a second, can still run with a fixed view distance or
  in the high 3D map), and a wet look, aquaplaning or storm effect that fails should no longer
  stay on after Off.
- The world server remembers the rail-bed join answers it has already worked out (up to 32 MB per process, same inputs, same
  result), which should cut the time of the first build near rail yards; `BNGE_RAIL_JOIN_MEMO=off` works every join out
  again. Not yet measured on a quiet PC.
- Cached terrain should stay consistent when Mapterhorn updates its elevation data. After this update, go online once
  and let your saved area or route finish downloading before your next offline drive.
- Painting roads, car parks and pads into the ground photos should take less time and memory (about half the time
  per photo on a four-core server share; the pictures are the same).
- **Generated ground is now the default.** The ground's and the roofs' colours are made from 10 m satellite colour
  and the map instead of downloading 1 m aerial photos, which should make places load faster, most where the photo
  servers are slow or have no photos. The ground can show less real detail where the map has none (unmapped ponds,
  drives and yards, crop stripes). To get the photos back, set **Ground** on the Graphics settings page to **Aerial
  photos** (then Restart world server). The Experimental "Generated ground" switch is gone; a setting saved before is
  not carried over, so everyone starts on the new default.
- **Generated ground on the Steam Deck and other small machines**: the shadow analysis of each map area is now kept
  on disk, which should reduce the time the ground takes to appear in places visited before and after the world
  server restarts its worker processes.
- Retired the Experimental "Road surface from aerial photos" setting (`BNE_PHOTO_SURFACE`). Roads should look the same as they do by default, and an old setting or variable is now ignored.
- **Ground photos use less of the world server's CPU**: their texture levels are now made with whole-number maths
  (about a third of the CPU they took before), and on machines with a graphics card the photo encoding should cost the
  server less. The ground photos of places you visited before are made once more on your next visit, then kept again.
  On a Steam Deck the server now uses the graphics chip only while you are parked or a teleport is loading, which
  may reduce the frame drops while driving.
- **BeamMP hosting:** the releases no longer carry the Windows and Linux host bundles with BeamMP's own server program
  inside. Get the server from BeamMP's own releases and add `BeamNG.Earth-BeamMP-Server-<version>.zip` (the mod and
  the server plugin). The Docker image is unchanged.
- Terrain blocks should be built a little faster on machines with several cores: more of the ground's per-point work
  (elevation, positions, water depth, land cover and the server's maths) is split over the world server's few threads,
  with the same ground as before.
- Finish fading cirrus to zero when real weather reports no high cloud, so the renderer does not keep an invisible
  cirrus layer active.
- **The first visit to each place after updating builds it again**: its road data downloads once more and its ground photos
  are made again, so that visit may load slower. After that it is kept again. Go online for that first visit (see also the Mapterhorn line above).
- Map data (Overture) can now update without an app update. When a new release is published, every place downloads its map
  data again once (about 50 MB each).
- Buildings: mapped OpenStreetMap outlines are now preferred over machine-learned ones where both exist (fewer stray or
  demolished buildings), small sheds are kept, hipped roofs get eaves, and buildings should no longer stand on racetracks or
  cranes on bridge decks.
- Distant ground colours now come from our own Sentinel-2 packs (ESA WorldCover) and EOX's 2016 imagery instead of EOX's 2023
  cloudless mosaic (removed for its licence), so far terrain may look a little different.
- Fewer and smaller downloads: Canada's lidar is asked for only in Canada, and the JSON hosts now use gzip (thanks anschl).
- Removed settings: the Experimental "Road surface from aerial photos" and "Generated ground" switches are gone (Ground on
  the Graphics page replaces the second); old values are ignored and not carried over.

### Thanks
Thanks to this release's contributors: glki6, crunchdomo, S-moreo (roads follow the land, manholes),
Mob1K7105 (Swedish and Bulgarian signs), Henner4746 (German bridge decks, deck and memory fixes), Rayenajlani001
(swissTLM3D), Madlykeanu (Autodrive), hertsoen-marvin (Avoid highways), jonathonbarton (main menu tile), Iliyarne (BeamMP GPS
and buildings), Tachy (vineyards, surfaces and tunnel cases), Austint30 (cliffs), Vivnix (Polish markings, building parts),
zolaski333 (bridge deck end step), Madderose (map controls), anschl (gzip), MihneaTeodorStoica (cirrus, rain above the cloud
base), teddante (two merged fixes), Deniall (the macOS CrossOver guide) and Icoolhed (tests).

## 1.10.1 beta (2026-11-15)

> **Join the TGForever Discord, [discord.gg/tgf](https://discord.gg/tgf), to chat, get help, report bugs or help
> develop the mod.** For help, that includes multiplayer:
> BeamNG.Earth isn't like a normal BeamNG mod (it runs its own app next to the game), so if something isn't working
> with BeamMP, it's almost certainly a BeamNG.Earth problem, not a BeamMP one. Please don't contact the BeamMP team or
> open BeamMP support tickets about it. BeamNG.Earth servers are hidden from players who don't run BeamNG.Earth
> (BeamMP can't install it for them: it needs its own app), so they only show in the BeamNG.Earth tab of BeamMP's
> server browser.

Works with BeamNG.drive 0.40.5.

> **BeamMP server hosts: please update your server's BeamNG.Earth files.** While players are connected, BeamMP runs
> the copy of BeamNG.Earth your server sends, not their own, so the multiplayer fixes below (the HUD flicker, far
> players' cars, the bridge guard) only reach your players once your server sends 1.10.1 (the Host package or the
> Docker image of this release).

### Fixed
- **Reduced the chance of falling through a bridge that hasn't loaded yet**: the car now slows down smoothly and stops
  short of a bridge whose road hasn't arrived, is held there as a last resort, and is put back on the road if it went
  over anyway; those bridges are also built first. Works in BeamMP too (only your own car is slowed). The user, after
  a fast drive: "I've fallen off the road many times because a small bridge didn't generate in time". Setting:
  World > "Slow down before bridges still loading" (on).
- **Far fewer freezes in BeamMP**: other players' cars far away (more than about 15 miles) are no longer spawned or
  rebuilt on your computer until they come near; each of those spawns and part changes used to freeze the game for
  0.5-4 seconds, even for players on the other side of the world (in one session: 240 spawns and 70 edits in 40
  minutes). Their latest car and paint appear when they get close.
- **Reduced the chance of the world server pausing for seconds while you drive** (2-7 s pauses in a BeamMP session,
  each holding up the world around you): the work done for every position update (which distant tiles to show, their
  texture sizes) now runs in native code and is skipped when nothing can change, and file work moved off the main
  loop. In our tests that work went from 5.6 to 2.7 ms per update at speed, and to almost nothing when stopped.
- **Faster road planning near railways** (Baltimore, rail yards): the railway step of a busy cell went from 0.6 s to
  0.02 s in our tests.
- **Fewer elevation downloads** from Mapterhorn (the free service our terrain heights come from): the same tile is
  no longer downloaded by several server processes at once, and parent tiles only when needed.
- Add-ons: the planned route's turn steps and legs (`gpsRoute().steps`) are no longer always empty (GitHub #1259,
  thanks SirColeslaw).
- **Reduced the chance of the HUD flickering and the UI becoming unusable after joining a BeamMP server** (GitHub
  #1302, thanks INSANE416): joining built the HUD twice in a row (BeamMP's layout, then ours), which could set off the
  UI's crash recovery again and again. The HUD is now built once, and only on BeamNG.Earth servers; a join on a stock
  map no longer leaves our layout waiting for your next single-player drive, and a missing UI file no longer holds
  the whole interface for 30 seconds.
- **Reduced the chance of BeamNG.Earth staying switched off after you leave a BeamMP server** (until the game was
  restarted: no BeamNG.Earth map, no BeamNG.Earth servers tab). BeamMP switches your copy off while you're connected;
  it is now switched back on as the session ends, also when you leave through Esc > Main menu and when the server
  sends an older copy of the mod.
- **Reduced the chance of the world never finishing loading with a low "Max RAM for BeamNG.Earth"** (3 GB, or Auto on
  8 GB and 4 GB computers): if one of the road helper processes closed, roads, trees and buildings could wait for
  good. The helpers are now started again by themselves, the server is never held below 3 GB, and the status line
  says when Max RAM is too low for the place you are in.
- **Hong Kong**: first visits no longer stall (the first road tiles came after up to 17 minutes, or never) and the
  server uses far less memory there (in our tests 22.9 GB down to 8 GB) (PR #1331 and #1337, glki6). Hong Kong's
  roads are planned again once after updating.
- **Reduced the chance of short server stalls on Windows** (6-9 s in a player's log): the CPU core split looked at
  every process on the computer each time (from PR #1328, OmdevShastri).
- **Windows, installed from the source ZIP**: the sky fix and the engine patches the .exe has were missing from the
  ZIP, so a source install ran without them; they are now included.
- Faster road tiles in cities with many stations, tunnels and ramps (in our tests on two Sydney tiles: ramps about
  30 s to 2 s, tunnel sides 3.9 s to 0.75 s, stations 55.6 s to 44.4 s) (PR #1283, #1315 and #1314, crunchdomo).

### New
- **Epic Games and no-Steam launch** (new; please tell us how it goes): on Windows the app now finds BeamNG.drive
  installed from the Epic Games Store, and it can start the game without Steam on Windows and Linux (`--launch direct`, kept for later
  starts; it uses the same user folder, so your mods and settings stay put). With several copies installed it asks
  which one to use (`--choose-game` to ask again). Steam players see no change. BeamMP on Linux still needs the game in
  a Steam library. Builds on ideas from PR #1309 (ProxyFirewall202).
- **Where you left off** now also remembers which way your car was facing, and starts you facing the same way.
- **Restart world server** button on the settings page: settings that need the world server to restart (Experimental
  features, Ground grid, CPU cores and priority, 3D models from 3dmr.eu, Max RAM's sizing, the cache folder) apply
  without closing the game; the world reloads around your car, which is held still meanwhile.
- **Experimental settings page**: features that could only be turned on with environment variables are now switches
  (all off by default; they apply when the world server restarts, with the Restart world server button): road signs (and the Dutch ones), French and European
  road scenery, guard rails at drops, widened entrances, right of way by road class, bumpy and rough dirt roads, tyre
  polish, crack networks and manholes, the road steepness limit, road surfaces from aerial photos, rougher land off the roads, rock faces in
  deep cuts, ground over shallow tunnels, more undersea tunnels, traffic through tunnels, solid railway rails,
  overhead railway wires, grouped level crossings, railway tunnels, rounded railway curves, closed 3D models,
  detailed Canadian lidar and showing the older world while a place rebuilds. With any of them on, places you visit
  are built for your settings (the shared prebuilt road plans are not used).

### Behind the scenes
- The BeamMP server's Docker image builds again (PR #1310, ReinderN).
- When the world server stalls, its log now records what every part of it was doing, to find the cause.
- Groundwork for faster first visits: lidar road heights and Mapterhorn's elevation archives can be read from
  prebuilt, signed downloads instead of the raw sources (switched on separately once published).
- Telemetry (only what you chose to share): network counts are no longer counted twice after a restart, and the
  elevation requests are split by what asked for them (counts only).

## 1.10.0 beta (2026-11-14)

> **Join the TGForever Discord, [discord.gg/tgf](https://discord.gg/tgf), to chat, get help, report bugs or help
> develop the mod.** For help, that includes multiplayer:
> BeamNG.Earth isn't like a normal BeamNG mod (it runs its own app next to the game), so if something isn't working
> with BeamMP, it's almost certainly a BeamNG.Earth problem, not a BeamMP one. Please don't contact the BeamMP team or
> open BeamMP support tickets about it. BeamNG.Earth servers are hidden from players who don't run BeamNG.Earth
> (BeamMP can't install it for them: it needs its own app), so they only show in the BeamNG.Earth tab of BeamMP's
> server browser.

Works with BeamNG.drive 0.40.5.

> **The first drive in each place is slower once after updating**: many road, tunnel, bridge, railway and building
> changes in this release change how things are planned, so the plans saved from earlier visits are worked out again on
> your first visit to each place. Later visits are fast again.

### Highlights
- **Steadier game speed by default** on Linux and Windows (the "Even frame pacing" setting is gone: steady game speed
  replaces it).
- **A lot faster first visits**: the whole horizon is drawn within a few seconds of a teleport, places you have been to
  come back from disk, and the server uses far less CPU per road tile.
- **Computers with 8 GB or 4 GB of memory** now get a lean mode, and everyone gets a **Max RAM for BeamNG.Earth** setting.
- **Tunnels** are planned as whole networks and get proper entrances; **roads** have smoother bends and follow the
  photos' pavement colours.
- **Buildings**: roofs follow their outlines (hips, gables, barrel roofs), open courtyards, measured roofs in more countries,
  and better landmarks such as New York's skyline.
- **Find a gas station or EV charger**: a station finder on the map, a "Nearest station" key and a low-fuel prompt
  (PR #1056, FluffyProgramming).
- **Distant skylines**: tall buildings beyond the far tiles now stand on the horizon, and far buildings are much cheaper
  to draw (in our Windows test at 45 mph through Midtown, frames over 100 ms from far building work went from 5 to 0).
- **Search for kinds of places**: type "race track", "rally", "off-road", "peak", "forest", "beach" ... in the map's
  search for real places near you and famous ones worldwide, or tap a category under the search box.
- **Fixed view distance now goes down to 1 km** (0.6 miles).
- **Send a report to the developers** from inside the game.

### New
- **Category search on the map**: "race tracks", "karting", "drag strip", "rally", "off-road", "rock crawling", "peaks",
  "mountain pass", "forest", "lake", "beach", "desert", "airport", "bridge", "tunnel", "dam", "canyon", "scenic drive"
  (plurals, typos and "near <place>" / "in <country>" work too) list nearby places from OpenStreetMap and famous ones from
  Wikidata, with their distance in miles and country. Quick category buttons under the search box, a marker on the map
  for the highlighted result, and keyboard and controller navigation as before. The nearby search asks OpenStreetMap's
  Overpass service once when you press Enter (never while typing), with your position rounded to about 0.7 miles.
- **Station finder** (PR #1056, FluffyProgramming): gas stations and EV chargers on the world map, a "Nearest station"
  button, the radial menu's Other ring and a key (Ctrl+Shift+Q), and a low fuel prompt (Settings: Low fuel prompt).
  Station data comes from weekly shards, so the finder works even where no map data is downloaded yet; EV chargers get
  OpenStreetMap's capacity and charge points.
- **Report to the developers**: a "Send to the developers" window lets you send a report with a screenshot, your exact
  location and logs. Nothing is sent until you press Send; home folders, user names, e-mail and IP addresses are removed
  first (the country, looked up from the connection, is kept). Reports are private.
- **Max RAM for BeamNG.Earth** (Settings): caps the world server's memory (Auto: a third of your RAM, 60 % on machines
  with 22 GB or more, at most 24 GB). The page shows how much it uses.
- **Road surface detail** setting (off / basic / full): road wear painted into the road: concrete joints and grassy
  edges on country roads, and on full also crack lines, repair patches, potholes, oil spots and autumn leaves.
  Low and Medium presets use less of it.
- **Ground grid** setting (2 m or 1 m): the Low and Medium presets use a lighter 2 m physics ground (GitHub #943, zolaski333's proposal).
- **Rumble strip sound** (PR #1123, ProxyFirewall202): a sound when you drift out of your lane on motorways and rural
  main roads in Australia, New Zealand and the US.
- **Terrain pixel error** setting (0 = off, default): keeps the distant ground's detail jumps under a number of screen pixels.
- **Soft slow-down when the world is behind** (off by default): a GTA-style drag instead of a hard stop when the next
  ground block is late at speed.
- **Adaptive traffic amount** (off by default; from PR #728, ProxyFirewall202): more cars in cities, fewer in the country.
- **German junction signs** (off by default, Settings > World; PR #878, Yukuhu): right-of-way signs, markings and traffic
  that gives way as the German rules say. **German Autobahn signs** (PR #999, Yukuhu) come with Highway signs, and
  **German town signs** (PR #892, Yukuhu) with Town signs.
- **Town signs are on by default** now, with Europe's regional scenery (poles, delineators, chevrons) as well.
  Town signs at forks and between grown-together towns (PR #1143, Robitnik); left-hand traffic signal booms and stop
  lines (PR #1134, zolaski333); US state welcome and recreation boards, and rural freeways stay unlit and not built-up
  (wyo-backroads). **Direction signs in towns**: far fewer, small boards on real poles (PR #883, Robitnik). Road rules
  follow real borders (km/h signs in British Columbia, German rules in Kehl; PR #1080, zolaski333), and Norway, Finland,
  Denmark, Iceland, Aland and the Faroes give way instead of STOP signs.
- **Modding API 1.3 to 1.8** for add-on authors: in-tunnel checks, posted speed limits (also on tunnel lines: PR #1069,
  ProxyFirewall202), places and buildings round a point (PR #1053, SwimmingRemy) and cached-only requests (PR #1218,
  SwimmingRemy), the planned GPS route (PR #1132), `toGame` / `toGeo`, a
  "rebased" event (PR #1183, DeRamp); see docs/ADDONS.md.
- **GPS routes through several stops for add-ons** (modding API `gpsSetRoute`; PR #1004, zolaski333).
- **More scenery from the map**: solar farms, container terminals, vineyards in rows, round bales after the harvest,
  camp site caravans, marinas, obstruction lights on tall buildings, jet fans in road tunnels, mapped street lamps
  (PR #981, wyo-backroads), power poles where a line's supports are mapped (PR #919, wyo-backroads), mapped benches,
  bins, hydrants and post boxes, dry stone walls (PR #1003, zolaski333), tower cranes at construction sites,
  region-appropriate bus shelters, mapped utility poles in every country (PR #894, Henner4746) kept off the carriageway
  (PR #1142, Robitnik), and distant forests drawn as clumps of stock filler (cheaper far forests).
- **Roundabouts** with a granite truck apron, a planted island, curbs, give-way lines and splitter islands (PR #1048, Robitnik).
- **Mediterranean look**: ochre and salmon facades, campanili church towers, Italian clay tiles, holm and cork oaks,
  olives and cypresses.

### Faster world generation
- **Far scenery after a teleport**: the whole horizon is drawn from coarse photo tiles within a few seconds, then refined;
  far tiles hidden behind terrain get smaller textures; far tiles in view get sharper ones where the screen needs it
  (e.g. mountain faces). In our tests the whole horizon was covered within 2-6 s.
- **Places you have visited come back from disk**: graded terrain blocks, the far field and ground photos are kept
  and restored in bulk instead of built again (in our tests a revisited place's far field went from 95-141 s to 7-9 s).
- **Something to drive on sooner**: after a teleport the first block shows flat painted roads until the graded block is
  ready (17-31 s sooner in our tests).
- **Teleport destination preload**: a place picked on the world map is loaded before you teleport.
- **First ground sooner**: in our tests a fresh place's first ground went from 5.2 s to 2.5 s (Spokane, Billings).
- **Road tags in a fraction of a second** from a weekly tag archive: 0.2-0.7 s instead of 8-10 s in our tests.
- **German cities stream faster** (in our tests Berlin road tiles 7.4 to 1.9 s, Munich 3.7 to 2.1 s; PR #1248,
  Henner4746), and first-visit road tiles come about 3.5 % sooner (PR #1238, crunchdomo).
- **Streaming ordered by time to reach** along the road graph at speed, so what the car will reach first is built first;
  work it can no longer reach is dropped. A teleport also drops the old place's queued work.
- **Much more of the road planning is native code** (roads, junctions, bridges, rail beds, stations, signs, roofs): in our
  tests road tiles used roughly 15-20 % less CPU in two rounds, and plan merging about 10x less. Plans should now be
  identical on Windows and Linux (deterministic maths).
- **Map data from Overture's own vector tiles** by default, and Sentinel-2 photo packs to zoom 13.
- **Fewer photo requests** per cold teleport, shared connections, and per-host limits that follow each provider's terms.
- **Busy machines**: the road-process watchdog tells busy from hung by CPU, which reduces the chance of slow first
  visits (central London) being restarted; efficiency cores count for less in the CPU split (PR #1256, crunchdomo);
  disk checks run off the server's main loop (PR #1116, Iliyarne; GitHub #1054); the catch-up boost no longer takes the
  game's cores with "World server priority: normal", and "Full priority loading" leaves the game its own cores.
- **Loading line** names what it is downloading and whether our own rate limit is holding it; it comes back while
  driving when the world is behind you.
- **Fewer cache files**: no more empty placeholder files for missing tiles, and Clear cache returns at once.
- **Hong Kong**: government LiDAR for road heights and 0.5 m terrain, LandsD aerial photos and decks (PR #1104, #1105,
  #1124, #1171, #1180, glki6).

### Smoother game
- **Steady game speed is the default**: a hitch's time is paid back slowly instead of in a burst. In our tests on a Manhattan
  drive, game speed over a quarter second stayed within about 1.1x (p95 1.23 to 1.11, p99 1.37 to 1.16). Windows gets it too.
- **Shorter ground block swaps** on Windows and Linux (terrain scans without per-sample divisions; on Linux unchanged
  ground textures are also kept). In our tests on Linux a 45 mph swap's median frame went from 42.1 to 33.1 ms.
- **Fewer long frames**: Lua garbage collection kept out of play, less garbage from server messages, server
  messages decoded over several frames, tree shapes loaded out of play, the engine's stock police spike strips left out
  of the collision work (PR #1155, jonathonbarton), fewer colliders behind a moving car (in our tests Steam Deck frames
  over 100 ms per Fells Point drive 27.5 to 13), no collision rebuilds while you roll slowly (jonathonbarton) or when far
  tiles change (PR #1091, SwimmingRemy), and far-field build work capped per frame (PR #1128, SwimmingRemy).
- **Parked cars cost less** on weak CPUs (at most 2 active on Low and Medium, cars behind you hidden only out of view).
- **Small details keep up** with the car: sidewalks, furniture and lights appear earlier at speed (in our tests with
  a 70 mph Fells Point drive, street lights went from 2.4 s of warning to 20.9 s).
- **Low-memory machines** (8 GB: lean mode; 4 GB: emergency mode): the server runs in fewer processes with smaller caches
  and a coarser far field. Worker processes give memory back when idle.

### Buildings and landmarks
- **Roofs**: pitched roofs follow the footprint's own outline (L, T, U), hipped and gabled roofs over any outline, barrel
  vaults for roof:shape=round, skillions keep their slope, open canopies, mapped roof data used as mapped, domes bounded
  on any outline, chimneys on pitched houses and roof colour taken from the aerial photo.
- **Courtyards stay open** instead of a solid city block; the same building mapped twice is drawn once.
- **Measured roofs and heights**: Germany (LoD2, PR #872, Henner4746), the Netherlands (3DBAG, PR #977, Vabian124),
  Switzerland, Liechtenstein, Estonia and Vienna, France's BD TOPO (from PR #456, Madderose) and New York's measured
  massing. Building parts without heights rise from the building's levels (PR #1021, Mikadily).
- **Landmarks**: parts dressed as parts of their building (one spire per church, domes on their drums, metal crowns,
  no bare steel masts, stone-coloured towers in masonry), pre-war towers in masonry from their construction years, a
  tower's lobby of glass doors, mapped water tower heights (PR #1005, zolaski333) and New York's rooftop water tanks.
- **Rooftop kit** worldwide: penthouses, stair and lift bulkheads, rooftop units; obstruction lights on buildings 150 m and taller.
- **Horizon skyline**: buildings 60 m and taller are drawn out to the horizon (from a weekly index of Overture's tall
  buildings), replaced by the real far buildings as you get closer.
- **Far buildings**: flat-roofed far buildings are drawn as simple walls with day windows, which is much cheaper to
  make (sloped, domed and steepled ones keep their shape); far building tiles and packs now stay under the engine's
  16-bit limit, which should reduce the "spiderweb" triangles some players saw in dense cities.
- **Building colours** mapped in OpenStreetMap (building and roof colours) are used where the map has them.
- **Greenhouses are glass**, storage tanks and silos are drawn, wind turbine bases are not buildings, buildings keep off
  roads and railway beds, passages through buildings (Estonia: PR #875 and #1001, mitzracing; London mews arches).
- **More stock roof and wall textures** (fish-scale slate, shingles, rubble stone, cinder block), night windows with
  individual brightness (PR #916, S-moreo), and a street lamp glow that fades with distance (PR #912, S-moreo).
- **Rail stations** from map data with platforms, roofs, footbridges, underpasses, name boards; **bus stations**
  (PR #1106 and #1023, Robitnik; station data shards: PR #1111, FluffyProgramming).

### Roads, traffic, Autodrive and GPS
- **Smoother roads**: bends use curvature-continuous transition curves by default (rounded bends: PR #937, Robitnik);
  roads side by side share one height; road bumps reduced at level crossings, mountains and short overpasses.
- **Highway lanes follow the map between junctions**: a carriageway changes from 3 to 4 to 5 lanes where its OSM ways
  do, the added lane tapering in (PR #880, DerEifrige-f).
- **Road widths measured on aerial photos** of 57 places: unmapped town streets include their parking lanes, and winding
  mountain roads are no wider than the real ones. Sidewalks run up to city building fronts, and busways and painted bus
  lanes are striped (PR #862, Vabian124).
- **Road colours from the photos**: roads, lots, squares and curb corners are painted in the pavement's own tone;
  concrete roads keep their light tone; untagged minor roads are judged paved or unpaved from the aerial; squares and
  cobbles are painted into the ground with their own textures (flagstone and tile paving as cobbles: from PR #971,
  teddante); raceway asphalt follows its banking (from PR #992, jonathonbarton).
- **Bridges**: suspension and cable-stayed spans between their towers, tower parts as one pylon, bridges without steps at
  their seams, pylon passages through towers, parapets and sidewalks along the whole deck, walled cuttings under decks
  and approach guard rails onto the bridge (PR #876, #877, #1000, #1006, mitzracing), road signs and noise walls kept
  on their bridge, and 3dmr.eu model bridges that meet their roads (PR #854, rootyandex-ux).
- **Overpasses and junctions** (several reports from GitHub, Vienna, Paris, Andalusia): lid junctions as one surface, raised
  junctions as a height, ramps up to overpasses smoothed.
- **Tunnels as networks**: a tunnel mapped in several parts gets joints at the floor of the whole network (GitHub #1160, #1161);
  new tunnel entrances with headwalls, collars and wing walls, shorter raked concrete hoods on lesser roads, tunnels in the
  shade by day, underpasses in a cutting, tunnels that no longer turn into trenches (PR #1008, chateau86), twin tunnels
  such as Tom Lantos (PR #1016, chateau86), split tunnels joined only within their own way (PR #927, maartenvd).
- **Railways**: rail beds from a lattice of node profiles, the same in every tile; switches and crossovers without steps;
  trains' buffer stops; rail trails draw no track; roads dip under rail bridges
  to the sign's height limit (PR #1193, Robitnik), and road bridges keep a road's posted height limit
  underneath them (PR #1267, S-moreo).
- **Germany's surveyed roads** (ATKIS Basis-DLM: width, lanes, surface; PR #1036, Henner4746) and one-way carriageways
  where OpenStreetMap places their lanes (PR #1014, Yukuhu).
- **Traffic**: rough mapped roads slow traffic (PR #1122, ProxyFirewall202), speeding traffic where it is common (US), regional
  traffic vehicles, a traffic cut guard that catches a car stopped at the graph's cut
  (PR #1102, SwimmingRemy), traffic signals in the Netherlands go from red straight to green (PR #1214, svenegaming-glitch).
- **Autodrive** (Madlykeanu): reduced the chance of spinning out after streamed-map updates (PR #1120) and of stops
  from disconnected local paths, duplicate roads in the AI graph and recovery while the game is paused (PR #1233, #1234,
  #1235); it keeps to the planned road through forks (PR #1148) and brakes and holds at the destination (PR #1141);
  a finished local path no longer restarts or stops short (PR #1139); recovery faces along the route (PR #1144); open
  underpasses stay in the AI graph (PR #1201); less hard braking at tiny road seams (PR #1202), no false GPS reroute
  when the world's origin moves (PR #1203); and fewer stops at sharp bends or where its projected path ends (PR #1274).
- **GPS**: route arrows at speed follow the route's line, a route across the date line is sampled the short way, and a
  failed re-plan keeps the route. **Car navigation screens** draw the road graph over the satellite photo (PR #472,
  iambobab).

### Windows, Steam Deck and Linux
- **Windows**: steady game speed and shorter block swaps are applied by the launcher; a game-folder file held for a
  moment is tried again instead of failing the block (PR #1243, crunchdomo); the worker memory ceiling should now work on
  Windows; revisit packs
  open without blocking deletes. The launcher starts the game first, and a crashed game left in the background is noticed.
- **Steam Deck**: road surfaces, sidewalks and buildings keep up at 45 mph, parked cars and colliders cost less (see above).
- **Linux**: block swaps keep unchanged ground textures (on by default after our teleport soaks); builds target glibc 2.35.
- **Docker image** of the BeamMP server, published with each release (PR #858, ReinderN).
- **Smaller download** (about 35 MB): the mod's textures ship as sources and are made into DDS when it is installed.
- Old updater copies should now be cleaned up (PR #947, zolaski333); reduced the chance of the BeamNG.Earth tab of
  BeamMP's server browser leaving extra copies after UI reloads (PR #1165, iambobab).

### Multiplayer
- **BeamMP leave**: your own BeamNG.Earth should now be switched back on once BeamMP's session is over.
- **BeamMP 1-2 fps** after joining: the server's copy of the mod now gets its own code, which should reduce the chance of the slowdown.
- A server host can set the server list address (`BNGE_SERVER_LIST_URL`); see docs/HOSTING.md.

### Fixed
- **Reduced the chance of a game freeze after cold teleports**: station boards and town signs were written as PNG,
  which the engine's texture cooker could hang on; all mod textures are now DDS.
- **Reduced the chance of roads drawn as gravel or grass** in mountains, residential areas and much of East Asia
  (Japan, China, Myanmar), and of ground photos painted before their roads arrived (GitHub #834, #824).
- **Reduced the chance of "stuck" road tiles**: better lock handling, and abandoned work is cleaned up.
- **Reduced the chance of floating or bare buildings and road dips** at several GitHub-reported places (floating
  buildings over roads, parapets on bridges, buildings blocking roads), and of bridges standing on a wall of terrain
  (the Pont de Normandie, GitHub #1098).
- **Reduced the chance of road and bridge clashes**: road cuttings under the sea are no longer flooded (the Brooklyn-Battery
  and Holland tunnels' approaches; PR #1088, zolaski333); race circuit outlines are no longer drawn as a track round the
  whole site (PR #1082, zolaski333); median barriers kept off the lanes (GitHub #1025); no double traffic lights; stop lines
  on one-way and single-lane arms; rail and footway bridge piers kept off roads; a railway over a short road tunnel keeps
  the underpass clear (PR #1094, doichoiboi); a road under a rail bridge keeps the track's level (PR #1024, ambafatima); a
  paved road keeps its own ground beside a dirt road, and junctions stay true to their ground (PR #1050, #1107,
  ambafatima; GitHub #771).
- **Reduced the chance of models shown as NO TEXTURE** (3dmr.eu models, GitHub #1072); Wikidata cantilever bridges are
  drawn as steel trusses only when they are steel (GitHub #1066).
- **GPS**: a route refused for too many requests is asked again (GitHub #1027).
- **Reduced the chance of flickering road paint**: markings and wear sit a few millimetres above the road.
- **Reduced the chance of glitches with very long buildings, sparse bridge elements and sharp corners in bridge decks** (PR #863 and #852, chateau86; PR #879, teddante).
- **Map weather badge** shows the moon at night under a clear sky (PR #1002, zolaski333).
- **Railroad crossing lettering** reads the right way round on normal and mirrored gates (GitHub #699).
- **3D map**: reduced the chance of a crash opening the 3D map with ReShade / DirectX 12 (the labels' window now stays
  in the game's window); the orbit target follows the view (PR #864, Vabian124).
- **Traffic U-turns at the graph's edge**: reduced the chance of cars turning around where the world ends.
- **Memory**: a cache shed also drops the street widths' reframed wall segments (PR #1223, josh-abrams).
- **Far scenery after a connection drop**: far tiles built without photos during an outage now get their photos once
  the imagery services are back, without a teleport (PR #1260, OmdevShastri).
- **Reduced the chance of freezes driving onto a new kind of ground** (rock, brick, cobbles ...): the game prepared each
  ground texture on its main thread the first time it appeared (5-12 s freezes at speed in our tests and two players'
  logs); the server now prepares them in the background when it starts.
- **Reduced the chance of world-building pauses**: a gas station lookup ran for every tile round the car on each
  position update (up to 4 s in a log).
- **Tree and bush density now follows the real ground distance at every latitude.** It used to grow the further a
  place was from the equator (a map projection effect): forests in Europe and Canada were too dense, Scandinavia and
  Lapland far too dense (up to about 4.6x at 69 degrees), and the tropics a little sparse. Expect visibly fewer trees
  and bushes in northern Europe (around 35-40 % fewer in the UK and Germany, about half in Scandinavia), slightly
  more near the equator, and about the same at 40 degrees (US mid-Atlantic, Spain). Flat forests should no longer show
  their trees in rows from afar.
- **The altitude app follows the game's units**: metres and m/s with metric units (it always showed feet).
- **Pasting works in BeamNG.Earth's text boxes** (map search, saved places, add-ons, settings): Ctrl+V now pastes from
  the clipboard (the game's browser could not).
- **Reduced the chance of "certificate verify failed" when sending a report** (and the anonymous statistics) on some
  Windows PCs: they now check certificates the way the map downloads already do (Windows' own verification).
- **Frame pacing**: where steady game speed can't be applied, the fallback frame pacer reduces the chance of holding
  back frames faster than 250 fps (seen as "LuaPre" time while driving), and turns itself off on a system whose timer
  is too coarse for it.

### Settings
- **Fixed view distance** now goes down to 1 km (0.6 miles; was 20 km), with 1 km steps. A fixed distance gets the fog it
  needs so there is no hard edge, and neither the cap nor the fog applies while the 3D map is open. Players asked for
  this.
- New settings: Max RAM for BeamNG.Earth, Road surface detail, Ground grid, Terrain pixel error, Low fuel prompt,
  Rumble strip sound, Soft slow-down, Adaptive traffic amount, German junction signs. Even frame pacing is removed.
- A first run on a computer with under 10 GB of memory picks the Low preset.

### Behind the scenes
- **You will be asked about sharing data again**: the performance data has new kinds (hitch and 1 % low statistics,
  each slow frame's context, session length, time since a teleport, the game's and the system's memory and VRAM in use),
  so the welcome page asks once more; nothing is sent before you choose (see TELEMETRY.md).
- A new public hosting guide for running your own CDN and backend (docs/HOSTING.md).
- Dependencies updated (PyO3 0.30); GitHub Actions moved to Node 24.

## 1.9.1 beta (2026-11-09)

> **Join the TGForever Discord, [discord.gg/tgf](https://discord.gg/tgf), to chat, get help, report bugs or help
> develop the mod.** For help, that includes multiplayer:
> BeamNG.Earth isn't like a normal BeamNG mod (it runs its own app next to the game), so if something isn't working
> with BeamMP, it's almost certainly a BeamNG.Earth problem, not a BeamMP one. Please don't contact the BeamMP team or
> open BeamMP support tickets about it. BeamNG.Earth servers are hidden from players who don't run BeamNG.Earth
> (BeamMP can't install it for them: it needs its own app), so they only show in the BeamNG.Earth tab of BeamMP's
> server browser.

Works with BeamNG.drive 0.40.5.

### Fixed
- **World generation stalling while GitHub is down**: during GitHub's outage on the night of 1.9.0, world gen could
  hang (players saw it stop at 15 %) while each server process waited on our railway, sign and regional data files
  hosted there. The copies already on your disk are now used straight away and refreshed in the background. In our
  tests, a first road tile with GitHub down went from 41 s to 6 s. A first run with nothing downloaded yet can still
  wait a little.
- **Distant scenery failing to load for good** after a crash, power loss or a full disk: a cached colour-match,
  shadow-removal or map-tag file left cut short or empty failed the distant tiles over it every time it was read; it
  should now be rebuilt. Since 1.9.0 this was by far the most frequent error in the performance reports.
- **Regular short freezes while driving through towns**: whenever the AI road network was updated around you (every few
  seconds at speed), the game's traffic-light system searched every object in the world for signal heads; it now checks
  only ours. In our tests that step went from up to ~150 ms to about 5 ms, and in a 100 mph drive through Manhattan
  the 22-25 hitches over 50 ms it caused per 5 minutes no longer showed up. This should make driving noticeably smoother.
- **Server stalls of a few seconds after teleports**: old files are now deleted in the background instead of on the
  server's main thread, which could hold every message to the game on a busy disk.

### Behind the scenes
- Error reports (only if you share performance data) now say which part of the server an error came from, so damaged
  files like the above can be found sooner.
- Release builds ride out short GitHub download outages.

## 1.9.0 beta (2026-11-09)

> **Join the TGForever Discord, [discord.gg/tgf](https://discord.gg/tgf), to chat, get help, report bugs or help
> develop the mod.** For help, that includes multiplayer:
> BeamNG.Earth isn't like a normal BeamNG mod (it runs its own app next to the game), so if something isn't working
> with BeamMP, it's almost certainly a BeamNG.Earth problem, not a BeamMP one. Please don't contact the BeamMP team or
> open BeamMP support tickets about it. BeamNG.Earth servers are hidden from players who don't run BeamNG.Earth
> (BeamMP can't install it for them: it needs its own app), so they only show in the BeamNG.Earth tab of BeamMP's
> server browser.

Works with BeamNG.drive 0.40.5.

> **The first drive in each place is slower once after updating**: several road and railway fixes in this release
> change how roads sit on the ground, so the road plans saved from earlier visits are worked out again on your first
> visit to each place. Later visits are fast again.

### New
- **3D map** (experimental): a Google Earth style map in the game view. Fly up from your car to see the whole earth,
  search for places, pick a spot with a click, set a GPS route or drive there. The 2D map stays; the map key opens
  the one you used last, and each has a button for the other.
- **The whole earth from high up**: far out (in the 3D map, or with any camera more than about 150 miles up) the earth
  is drawn as a globe with its photos instead of an empty blue sky.
- **3D map compass** is now a needle (red half to north) that turns with the view; click it to turn the view
  smoothly back to north. Esc closes the 3D map.
- **Altitude app**: a new HUD app with your height above sea level, above the ground and how fast you climb or fall
  (feet, miles past 10 miles up). It's hidden by default: add it from the apps menu, under BeamNG.Earth.
- **Add-ons page** (Settings > Add-ons): install, update, turn off and remove community add-ons, including ones you
  add from GitHub (paste owner/name or a link). The page names the author and asks before the first install. Add-ons
  can use a new modding API (position, place names, teleport, GPS, notifications). See docs/ADDONS.md. The first
  listed add-on is MadMerick01's Worldwide Trucking Career: Dangerous Contracts, and the list now updates online, so
  new add-ons can appear without a BeamNG.Earth update.
- **Anonymous statistics, your choice first**: a welcome page now asks every player what to share before anything is
  sent: anonymous usage statistics, performance data and network load, each with its own switch (the boxes start from
  your region's privacy rules). Nothing is sent until you choose. Performance data (frame rate, hitches, how well the world keeps up; no place or name) is sent by releases too now, only if you tick it. What is collected and why: TELEMETRY.md. Public
  players and performance pages: earth.tgforever.net/players and /performance.
- **Footbridges** over rivers and valleys: mapped walkway bridges get a deck, parapets and piers (PR #958, zolaski333).
- **Raceways** follow the track's own shape with its banking (PR #956, zolaski333).
- **Beaches**: no more rocks or bushes on sand, and grass near the shore is sand where it should be (PR #955).
- **Portugal**: sharper ground photos from the national 2018 and 2021 orthophotos (PR #868, zolaski333).
- **Interstate trucking** (PR #773, Tann2019): a Highways map layer, state speed limits, highway traffic both ways.
- **Roofs**: domes and onion domes (PR #801, dejvidku), and lean-to, half-hipped, pyramidal, mansard and gambrel roofs
  (PR #820, Henner4746) drawn as mapped.
- **Underwater tunnels** are built through instead of being left out (PR #822, zolaski333).
- Opt-in regional scenery for Europe: country poles, delineators, chevrons, town and direction signs (PR #505,
  exencendre, `BNE_REGIONAL=on`), and town entry and exit signs (PR #597, fuxau, `BNE_TOWNSIGNS=on`).

### Fixed
- **Car resetting by itself when stopped**: since the last few development builds, a stopped car could reset in place
  again and again while the world around it loaded. It should now only be re-placed when it's actually in water.
- **3D map button on the 2D map** showed a Lua error and did nothing; it should open the 3D map now.
- **GPS route on the 3D map** was only drawn near the car over land (the rest lay at sea level, under the ground);
  it should now follow the route's own heights all the way, over mountains too.
- **Lines across the 2D map** zoomed far out: country borders crossing the map's edge were drawn as long strokes
  across the whole map; they should now stay in one piece.
- **Steam Deck in Game Mode**: the world server could crash at start (Gamescope's graphics layer); it should start
  normally now.
- **Full disks**: the download cache now always leaves free space on its drive (5 % of the drive, 2 to 10 GB), whatever
  its size limit, and frees space when the drive runs low. Players' reports showed many "no space left on device"
  errors.
- **"The road workers may be stuck"**: that message in the server window was about a road tile that wasn't ready
  after 90 seconds, which can be normal on a first visit. It now says so; clearing the cache doesn't help with it.
- **Drive nearly full**: the status line now says when your drive is running out of space (it made far tiles and
  blocks fail with "No space left on device").
- **First ground failing to load**: the first terrain block now retries a failed load instead of leaving you on a flat
  plane (PR #831, zolaski333).
- **Saved areas stuck at 99 %**: items that keep failing are reported as unavailable and the area finishes (PR #950);
  world builds of saved areas fetch the gas station data first (PR #952, tlhsa).
- **Railways**: abandoned lines no longer cut walls into mountainsides (PR #953); old lines mapped across a motorway no
  longer dip it (PR #946); rail viaduct decks no longer spike up (PR #949, ambafatima); sidewalks and kerbs stop at
  level crossings (PR #954).
- **Dirt roads on coarse elevation** no longer ride its noise (PR #951); **hairpins** are bevelled instead of pinched
  (PR #807).
- **Overpasses at road level**: an overpass mapped in several parts (Italian and Irish motorways, GitHub #967, #960)
  should now lift clear of the road under it, and a road ending just short of its junction no longer leaves a 5 m step
  there (PR #973, #983, zolaski333).
- **Stations over roads**: a building mapped above the ground with a road through its corner (Perth's Noranda Station)
  is lifted over the road instead of standing across its lanes (PR #984, zolaski333).
- **US rural highways** without a mapped speed limit: traffic drives 55 mph (45 on tertiary roads, 65 on trunk roads)
  instead of town speeds (PR #970, zolaski333).
- **Add-ons page**: typing in its boxes no longer drives the car (PR #931, Henner4746).
- **Car navigation screens** could stay blank (grid lines, no map): the screen's first request could be missed,
  so cars now ask again and should show the satellite map. It also zooms smoothly as your speed changes instead of
  flashing grey between zoom levels.
- **Damaged cache files**: a sea or tree cache file left empty or cut short (after a crash or power loss) failed the
  distant scenery and ground over it every time; it should now be rebuilt. This was likely behind the most frequent
  error in the performance reports.
- **Bus shelters** stand on the pavement, clear of roads, facing their road (PR #889, Robitnik).
- **Swiss utility poles**: most low-voltage lines are underground there, so far fewer generated poles (PR #945).
- **Big trucks on wide highways** in the machine-learned building footprints are no longer drawn as buildings (PR
  #926, chateau86).
- **Cache folder**: a drive-relative path (like `c:games`) is refused with a message instead of being put somewhere
  unexpected (PR #948).
- **Noise walls and fences on bridges** stand on the deck (PR #800, dejvidku).

### Faster and smoother
- **Road tiles on first visits**: more of the road planning is now native code (lane tags, lane counts and flow,
  bridge decks, overpass checks); in our tests a road tile took roughly 20-40 % less CPU (a dense Manhattan tile the
  most), which should help roads, sidewalks and markings keep up when you drive fast into new places.
- **Fewer server stalls**: several causes of "event loop stalled" were removed (process checks, session folder
  cleanup, geotile sorting, far field selection).
- **Steadier frame rate**: less garbage from the mod each frame (distant traffic, performance log, and the world
  server's messages: a burst of small ones made about 60x their size in garbage), trees' data kept outside the Lua
  heap, fewer full garbage collections.
- **World generation**: water plans on their own thread (PR #904), trees built in batches (PR #907), power-line tower
  checks and ramp planning in native code (PR #861 core, about 23x faster ramp math), a second prefetch process on
  big machines, and the terrain texture size fix that removed 2.6-3.5 s freezes at block swaps (PR #885).
- **Memory**: less memory for map data and tag data on small machines (PR #897 and more caches let go when memory is
  short).
- **Our own photo server** for Sentinel-2 imagery (tiles.tgforever.net) and USGS at 100 requests a second: faster
  ground photos on first visits.

## 1.8.2 beta (2026-11-05)

> **Join the TGForever Discord, [discord.gg/tgf](https://discord.gg/tgf), to chat, get help, report bugs or help
> develop the mod.** For help, that includes multiplayer:
> BeamNG.Earth isn't like a normal BeamNG mod (it runs its own app next to the game), so if something isn't working
> with BeamMP, it's almost certainly a BeamNG.Earth problem, not a BeamMP one. Please don't contact the BeamMP team or
> open BeamMP support tickets about it. BeamNG.Earth servers are hidden from players who don't run BeamNG.Earth
> (BeamMP can't install it for them: it needs its own app), so they only show in the BeamNG.Earth tab of BeamMP's
> server browser.

Works with BeamNG.drive 0.40.4.

### New
- **Direction signs** in Germany, Poland, Czechia and Ukraine: boards before junctions with the road numbers, the places ahead and their distances (city names also in English). On by default; Settings > World > Direction signs turns them off (PR #754, Robitnik).
- **Wind turbines** at the turbines mapped in OpenStreetMap worldwide (about 470,000), using the game's own ETK turbine with turning blades, sized to the mapped height where known (PR #665, wyo-backroads).
- **Downloads on the loading bar**: while the world loads, the loading bar now starts with what it is downloading
  ("downloading 14 files · 1.1 MB/s"), and when the car is held at the edge of the ground, the message says what the
  world is downloading, so you can tell when it's waiting on your connection.

- **Place search** (PR #738, Henner4746, GitHub #602): the map's search asks Wikipedia and Wikidata as you type and OpenStreetMap's Nominatim for streets and house numbers when you press Enter, ranked together; it also answers questions like "highest bridge in Switzerland".
- **EV chargers** (PR #716, FluffyProgramming): mapped EV charging stations get stock chargers you can charge at.
- **Swedish roads** (PR #686, Mob1K7105): Swedish line markings (2+1 roads with their barrier, edge and warning lines), road signs (speed limits, give way, moose warnings, motorway signs), rail crossing props and roadside posts.
- **US highways** (PR #471, cody196): motorways and trunk roads without a mapped lane count get two lanes per carriageway (one on a one-way ramp), lane counts are taken only from the road's own map data, green mile markers in Michigan, Kentucky and southern Indiana, Kentucky's I-65 / I-75 median barriers, and exit signs sized to their content with paired destinations on one gantry.

- **Golf courses** (PR #691, AnthonyGraceffa): mapped courses get their greens, fairways, rough and bunkers painted, and a
  flag at each mapped hole.
- **Worn dirt roads** (PR #677, RiDexSS): minor gravel and dirt roads get potholes, broken patches, the odd deep pit and
  a lean to one side; main dirt roads stay smoother, forest tracks are rougher. (The rougher land off the roads from
  the same PR is off for now.)
- **Sidewalk decoration that follows the street** (PR #670, wyo-backroads): street trees, hydrants, benches and bins
  now go where a street is really built up (buildings, shops, land use around it) instead of on every town street.

- **About page**: buttons to open the GitHub project, the TGForever Discord and Ko-fi, and a list of everyone whose
  code is merged into this version (click a name to open their GitHub page). The settings page is wider in the
  pause menu, and the two imagery lines that always said "off" are gone. The Feedback page's "Posting it" has a
  button that opens the GitHub issues.
- **Update prompt in the launcher** (PR #737, dejvidku): when a newer BeamNG.Earth is out, the launcher asks whether to install it before the game starts.

### Fixed
- **Launcher closing at once after an update**: if the downloaded new version can't start (for example blocked by an antivirus), the app now says so and starts the current version instead of closing right away. On Windows the launcher also keeps a log (`%LOCALAPPDATA%\beamng-earth\logs\launcher.log`) to send us when something goes wrong.
- **AI on tracks**: AI cars following you (or chasing you) can now drive on dirt and farm tracks instead of going into the trees beside them; random traffic still stays off them (GitHub #756).
- **Place name near borders**: the status bar should no longer name a city across a border (Windsor, Ontario showed "Detroit, Michigan"; the two Niagara Falls swapped).
- **Map data** comes from the newer Overture Maps release (2026-10-21), with about a month more of OpenStreetMap edits. The road and building data is downloaded again once per place, so the first visit to places you've already been can be a little slower after this update. (The old release is about to be removed by Overture, which would have stopped new places from loading roads and buildings.)
- **Download along route** also fetches the ground photo along the route now, not just heights and map data, so a pre-downloaded drive should stop less often to download (GitHub #755).
- **Map never loading (car on a flat plane, "loading terrain" for good)**: when the game used another BeamNG user
  folder than the app (for example a `-userpath` in Steam's launch options), the app wrote the world where the game
  never looked. The app now uses a `-userpath` from Steam's launch options, and the game tells the app which folder it
  really uses: if they differ, you get a message in game and the next start uses the game's folder (GitHub #770).
- **Pre-downloaded areas and routes** should download again: they stopped while you were in the world on recent
  development builds (PR #779, Tann2019).
- **Faster map data on first visits** (PR #768, brechtknecht): the map data queries use about half the CPU, so the
  first roads of a new place should show up sooner, most on PCs with few cores.
- **Ground held at the edge with the next block ready** (PR #767, brechtknecht): reduced the chance of finished blocks
  waiting seconds before they are sent to the game when the server is busy, mostly on Windows (#725).
- **App closing by itself on Windows while the game runs**: on a busy PC, a slow check of whether the game was still
  running could be read as "the game closed", and the app stopped the world server a few minutes in. A check that
  fails or takes too long no longer counts as closed, and the app waits a few seconds longer before deciding.
- **BeamNG.Earth missing after a BeamNG.drive update**: after a game update, BeamNG turns all mods off and keeps
  them off until you re-enable them in its main menu. The app now turns mods back on before it starts the game (the
  same as the main menu's button: each mod comes back as it was in your mod list). The very first start right after
  an update may still come up with mods off; the app tells you, and it should be fixed from the next start.
- **Faster near rivers and streams**: rivers more than about 1.2 km away are no longer drawn as water objects (the
  ground photo shows them there); in a test drive along the coast west of Genoa, about 25 % more frames per second.
- **Big buildings drawn as one small piece** (Ülemiste keskus, Tallinn, #608): a building mapped with a few small
  parts was drawn as those parts alone, the rest of it bare ground. Where the parts cover less than half of a
  building with its own mapped height, the building should now be drawn too, its parts on it (PR #759, mitzracing).
- **Tilted roundabouts**: a mapped roundabout on a trunk road or motorway was banked like a motorway curve, the tilt
  changing at every joining road; roundabout rings are now level across (PR #760, mitzracing).
- **Less writing to your drive near rivers and lakes**: the water maps the world server keeps for quick lookups are
  now stored without their dry land, about 9 times smaller in a test drive through inland Czechia (they were about a
  tenth of all its writing).
- **Sidewalks**: no more sidewalks along motorway and trunk ramps or fast one-way main roads (PR #752, Robitnik).
- **Dirt tracks** show more clearly in the ground photo (PR #751, Robitnik).
- **Lines at bridge ends**: reduced the chance of a road's centre or lane line fanning out to the bridge's full width where the road meets a bridge (GitHub #739).
- **Issue reports on Windows**: the in-game report's GitHub link should open again (it was too long for Windows; GitHub #743); the report window no longer tells you to run a Python tool, which only works from the source code, GitHub #744).
- **Traffic on highways**: reduced the chance of traffic cars ahead of you vanishing while you drive at highway speed (GitHub #353).
- **Faster first visits in the US**: a road tile no longer waits again and again for the bridges' lidar data once one has been slow (a cold road tile in Denver: 132 s -> 69 s; the roads ahead of a car at 100 mph went from often missing to ~1.2 km ahead). Also, a block's ground photo is rendered beside the blocks instead of in their way (fewer "reached the edge of the ground" warnings on first visits).
- **The game with the app closed**: the mod tries to reach the app once every 30 seconds instead of every 2 when you're not on the BeamNG.Earth map (GitHub #741).
- **BeamMP on Linux** started from a system-wide install folder (PR #747, xstraok).
- **Bridges**: reduced the chance of overlapping road surfaces (and bumps) where a short bridge branch forks off another (PR #720, redthepro), of roads dug too deep under an overpass whose map line ends down its embankments (PR #736, mitzracing), and of lamp posts, signs and power poles standing in a carriageway or reaching into a bridge deck above (PR #629, MihneaTeodorStoica).
- **Minimap roads**: the minimap's road lines should keep up at speed (they come from the whole road map round the car, which now reaches further ahead of a moving car) and should no longer break off in tunnels and mapped underpasses.
- **Launcher closing with the game**: on Linux the launcher should now close about 5 seconds after you close the game, instead of about 30.
- **Steam Deck in big cities**: on machines with less than 20 GB of RAM, a world-building process that grows past about 1.2 GB now drops its caches between jobs, which should reduce running out of memory (swapping, the game's interface being closed by the system) in dense cities like Manhattan. One per-road memo that grew for the whole session is now capped on every machine.
- **Steam Deck and PCs with less than 20 GB of RAM**: the low-memory settings (fewer world-building processes, smaller caches, the photo colour analyses off) should apply again. Since 1.7.3 they were skipped, so these machines used a desktop's share of memory and CPU (on a Steam Deck the world server took about 7 GB and pushed the game into swap), which could cause stutter and slower loading.
- **Less memory for the world server**: the gravity model's tables are read from disk as needed instead of kept in memory (about 130 MB), and the world-building processes keep a slimmer copy of the airport database (about 13 MB less each).
- **Railway hitch**: reduced the chance of a short freeze the first time a railway loads in a session (its materials are now set up when the world loads).
- **Mapped billboards on Windows**: the Windows app should include the billboard data again (1.8.0's left it out, with a "billboards.npz is missing" warning at every start).
- **Crash logs kept**: the app now keeps the previous two runs' server logs (server.log.1, server.log.2), so a crashed session's log is no longer overwritten by the next start (GitHub #687).
- **Cars you're in stay yours**: a car a local player sits in (split-screen seats, or a traffic car you got into) should no longer be recycled by traffic, switched off or removed as a far car (thanks MihneaTeodorStoica, #633, GitHub #499).
- **Much less writing to your drive**: the world server should write far less to your SSD while you drive. A warm
  150 mph test drive went from about 96 GB to about 26 GB an hour. Block photos are saved as JPEG instead of
  uncompressed PNG, the world's 3D shapes are saved compressed (the game reads them directly), each block's photo is
  no longer drawn twice, distant ground textures you've seen before are linked from the cache instead of written
  again, and the elevation cache no longer writes the same tile several times or throws away tiles it still needs.
- **Smoother world server on desktops**: the distant ground textures and block photos with the photo corrections on
  (the default on PCs) are made in the helper processes instead of the main one, so the main server process should
  stall less while you drive.
- **Edge-of-the-ground holds with the next block ready**: reduced the chance of a "reached the edge of the ground"
  hold when the next block was already built: the server could wait several seconds (once over a minute under load)
  before handing it to the game (#725).
- **BeamMP closes with the app on Windows**: BeamMP's launcher should no longer keep running after you close
  BeamNG.Earth (Steam showed the game as still running, and cache files stayed locked) (#727).
- **Fewer server stalls while driving**: two things that could hold up the world server's main loop for seconds
  (cleaning up dropped tiles' files, and a slow start of a helper queue) were made much lighter or moved off it.
  Stalls over 2 seconds are now written to the server log with what caused them, to help with bug reports.
- **Vehicle dashboard**: the BeamNG.Earth screen in cars now only returns to the car's own screen page (a GitHub code
  scanning finding).
- **First visits on slower connections**: the world should wait less for map data on a slow or distant
  connection: large map data reads now go out as several smaller downloads at once, the map data ahead of the car is
  fetched several places at a time, and in US cities the bridge height scans no longer hold up the roads (on a slow
  connection the session goes on without them for a place and tries again next time).

## 1.8.1 beta (2026-11-04)

Works with BeamNG.drive 0.40.4.

### Fixed
- **Multiplayer freezes at every new ground block** (BeamMP servers on 1.8.0): the server download's mod files were
  dated a few hours in the future for players west of UTC (the Americas), so the game rebuilt its ground textures at
  every block it loaded, freezing for 15-25 s at a time. The files are now dated in the past in every time zone, which
  should stop those rebuilds. Server owners: replace `Resources/Client/beamng_earth.zip` with the one from this
  release's BeamMP server zip.

## 1.8.0 beta (2026-11-04)

> **Join the TGForever Discord, [discord.gg/tgf](https://discord.gg/tgf), to chat, get help, report bugs or help
> develop the mod.** For help, that includes multiplayer:
> BeamNG.Earth isn't like a normal BeamNG mod (it runs its own app next to the game), so if something isn't working
> with BeamMP, it's almost certainly a BeamNG.Earth problem, not a BeamMP one. Please don't contact the BeamMP team or
> open BeamMP support tickets about it. BeamNG.Earth servers are hidden from players who don't run BeamNG.Earth
> (BeamMP can't install it for them: it needs its own app), so they only show in the BeamNG.Earth tab of BeamMP's
> server browser.

Works with BeamNG.drive 0.40.4.

### New
- **World server CPU settings** (Settings > Performance): how many CPU cores the app builds the world on, and its
  priority. On an older 4-core CPU, 2 cores at normal priority can load the map much faster (thanks dejvidku, #589,
  GitHub #529).
- **Full priority loading** (Settings > Performance, off by default): when you join the world and after a teleport,
  the app builds the place on every CPU core and the game keeps two, until the place around you has loaded.
- **Faster loading at high speed**: the ground photo of the block you are driving into is now made beside the rest of
  the world's work instead of behind it, and above about 90 mph a quick version shows first, so the car is held at
  the edge of the loaded ground far less often (blocks ready in about 1 s instead of 6 s at highway speed).
- **Proxy support**: the app's downloads go through the HTTP/HTTPS proxy set on your computer (HTTPS_PROXY /
  HTTP_PROXY / NO_PROXY, or the system's proxy setting), for networks that need one (thanks antonstamov, #584).

- **Lane counts through merges and splits**: where the map gives a lane count for some pieces of a motorway or
  highway but not others, the pieces without one now take theirs from the lanes flowing in and out (a 4-lane road
  plus an on-ramp goes on with 5 lanes), so roads and bridges keep their width through interchanges instead of
  narrowing to the default after every ramp.
- **Smoother exits on bridges**: where a ramp's deck parts from the main road's, the two now separate at a pointed
  gore with the barriers meeting at its tip, instead of a square slab end and a stepped wall.
- **Smoother bridge edges at ramps**: where an on-ramp adds a lane on a bridge, the deck now widens on the ramp's
  side only, its far edge carrying straight on, instead of stepping out on both sides.
- **Bridge approaches from lidar** (US): the roads leading onto a bridge now follow the lidar's measured road surface
  up to the deck, so their embankments (often narrower than the road, smoothed away by the elevation model) are there
  and the road meets the deck at its real height instead of 2-4 m under it; side-by-side carriageways rise together.
- **Ramps merging side by side**: where two ramps join into a new road (or a road splits in two) with no one road
  going on, the two now lie side by side across the joined road with its edges carrying straight on, instead of
  both starting centred on its middle with the deck's corners sticking out.
- **Wider motorway shoulders**: motorways with three or more lanes each way have 10 ft shoulders.
- **Medians on bridges**: the two directions of a divided highway no longer merge into one open slab on bridges:
  close together they share a median barrier, further apart they stay separate decks with their own railings.
- **Lane lines through merges and splits**: where a ramp adds or takes a lane, the lane lines now carry on from the
  road before instead of jumping sideways, with the new lane opening on the ramp's side.
- **Sidewalks on bridges**: a city street's bridge now carries the street's sidewalks across, the deck and its railings
  that much wider, instead of the sidewalks stopping at each end.

- **Mountain pass roads**: roads that climb in switchbacks (the Stelvio Pass) are now drawn about 20 ft wide with
  edge lines only, like the real ones, between a stone retaining wall cut into the hillside and a low stone parapet
  along the drop, instead of a wide road with a centre line on a broad graded shelf; and no made-up utility poles along them.
- **Wider hairpins on mountain passes**: the road now widens through each hairpin as real switchbacks do (about
  33 ft at the turn instead of 20 ft), so cars and the AI traffic can take them without running onto the island.

- **Retaining walls that hold the hillside up**: the ground above a retaining wall now runs on from the wall's top
  instead of dipping into a trench behind it, and on mountain roads the strip behind the wall's stone top is the
  same rocky ground as the slope, not a band of grass that made the walls look several feet thick.

- **Sharper ground near the car**: the ground you drive on is now made of 1 m (3 ft) squares instead of 2 m (6 ft),
  the same detail as the stock maps, so road edges, ditches, curbs and the ground meeting walls are much closer to
  the real shape. The block of ground around the car is now 1 km across instead of 2 km; the land beyond it is the
  distant terrain as before.

- **The graphics card does more of the world's work on Windows too**: the ground photos' and distant land's texture
  compression and the colour matching between imagery sources now run on the GPU on Windows as on Linux and the
  Steam Deck (they ran on the CPU there since 1.6.1), in short pieces so the game's frames are never held up.

- **Keeping up at speed**: when the world falls behind a fast car, the app borrows some of the game's CPU cores for a
  few seconds to catch up; the ground's stand-in photo is made alongside each block instead of after it; trees are
  built beside the roads instead of in the app's busiest process; and on a first visit the ground under the car comes
  without its road levelling first (the levelled ground follows a few seconds later) instead of the car being held.
  On a test drive at 100 mph through Manhattan on an empty cache, the car was held for over a minute in total
  before and not at all after; road tiles now come before trees when both are waiting, and each block's quick
  stand-in photo is made once instead of up to five times.
  Above about 123 mph the full ground photo is drawn only for the block you're on (the quick photo covers the rest
  until then): before, each block's photo took 3-7 s and was often finished after the car had left it.
  With a GPS route, the ground ahead is now built along the route, round its turns, instead of straight ahead.
  The app's extra CPU while catching up now stays on until the world has caught up (it could be switched off for
  the rest of the drive) and borrows less from the game (one core instead of half the game's cores).
- **Less repeated work on first visits**: each map cell's road details (bridges, levels, lanes) are now worked out
  once per app process instead of again every time the cell is reloaded (on a Manhattan test drive the same cells
  were worked out up to 44 times). Building a road tile in a dense city is also quicker: on a slow test machine,
  a set of Manhattan tiles took about half as long as before.
- **Held at the edge, the app takes every core**: when the car is paused waiting for its ground, the app builds it
  with all of your CPU cores (the game is paused anyway), as Full priority loading does after a teleport.
- **Cached places stay cached across updates**: the app's saved world (road plans, road tiles, far scenery) was
  thrown away with every update of the app; now only when the code that builds it changes. The slowest parts of it
  (the road levelling plans and each map cell's road details) are now kept across updates unless an update changes
  how they come out, so a place you've visited before should come back much faster after updating.

- **Multiplayer: the server shares the world building** (in testing): a BeamMP server running BeamNG.Earth now keeps
  the road levelling plans its players build (the slowest part of making a place) and sends them to every player
  who comes there later, instead of each one working them out again: in a test with three players in Manhattan, the
  third one got 8 of the 9 areas around it from the server. It goes over the BeamMP connection, with nothing to set
  up; the server can also hold baked packs of areas, and its machine can build ahead of the players with the new
  share helper (see the README).
- **Shared road plans** (experimental, off by default; thanks redthepro, #693): `--world-cache export / serve /
  fetch / verify` packs the road plans one machine has built into a checked bundle that other players can fetch, so
  their app reuses them instead of planning those roads again. See docs/SHARED_WORLD.md.
- **Ready-made BeamMP host bundles** (thanks redthepro, #693): the releases also carry a Windows and a Linux zip with
  the BeamNG.Earth server plugin, BeamMP's own unmodified server program (v3.9.3, checked against BeamMP's published
  checksums), its licence and source, and a config with an empty AuthKey for your own.
- **BeamMP start limit**: if BeamMP isn't ready within 30 seconds the app now stops it and carries on in single player
  (`--beammp-wait SECONDS` waits longer) (thanks redthepro, #693).

- **Mapped world props** (thanks AnthonyGraceffa, #528): cell and water towers, containers in yards, billboards,
  barns, chain-link fences and noise walls, picnic tables in parks, bus shelters; farmland drawn as planted rows and
  orchards as tree rows.
- **Gravel roads**: many more country roads should now come out as gravel instead of asphalt. The app reads
  OpenStreetMap's own surface tag first (so "compacted" and "fine gravel" roads are gravel, not dirt), treats plain
  "unpaved" car roads as gravel, and where the mapped minor roads around a road are mostly unpaved, its untagged
  neighbours are gravel too (never in towns). Gravel and dirt roads are drawn as rutted strips that fade into the
  ground (thanks AnthonyGraceffa, #455), in a lighter gravel colour. In test places: Estonia's farm roads and Iowa's
  driveways went from asphalt to gravel.
- **Distant traffic lights at night** (off by default; thanks COBAzBzHOCKAX, #641): moving headlights and taillights on
  distant roads and bridge decks at night, without real cars. Settings > Distant traffic lights; Low / Medium / High
  set how many. Its per-frame cost was cut to about a quarter of the original's in a test over Los Angeles (High: 0.8
  -> 0.2 ms a frame).
- **More gas stations** (thanks FluffyProgramming, #502): stations only OpenStreetMap knows about are laid out too, pumps
  are found further out from a station's pin, and big travel centres (Buc-ee's and the like) come out at their real
  size.
- **3D models from 3dmr.eu** (thanks rootyandex-ux, #626): models from the open 3D Model Repository for OpenStreetMap
  (bridges you can drive on, monuments) are placed in the world where they're mapped, and your own .stl / .glb
  objects too (see local_models/README.md). Settings > 3D models from 3dmr.eu turns them off.
- **Landmarks as their own models** (thanks dejvidku, #593): the Eiffel Tower, the Arc de Triomphe, Big Ben, the
  Colosseum and the Statue of Liberty.
- **Tram bridges** (thanks MihneaTeodorStoica, #631): mapped tram bridges are drawn as narrow concrete decks with the
  rails set in them.
- **Live profiler** (thanks PaperboyNZ, #678): an optional window (off by default) showing where the game's and the
  world server's time goes: CPU, GPU, network, disk and server tabs.
- **Web viewer for developers** (thanks whattheheckman, #701): a browser view of exactly what the world server sends
  the game (native/viewer, run on its own).
- **Roads load further ahead at speed**: the road meshes ahead of a fast car are now built about 30 seconds of
  driving ahead (up to about 3 miles) instead of 14 seconds (1.2 miles). On our slowest test PC at 120 mph the roads
  were about twice as far ahead, and the car no longer caught up with the last built road on a 9-mile drive.
- **Lower tree settings** (GitHub #714): Tree density has a new **Lowest** (fewer trees than Low) and Tree draw
  distance a new **Nearest** (about half a mile), for forests on mid-range PCs.
- **Faster world building**: road tiles take less CPU to build (street props, junction corridors and the ground under
  bridges are worked out with much less repeated work; about 5 of the 55 CPU seconds a block of city tiles took).
### Fixed
- Reduced the chance of being held at the edge of the ground when an imagery service keeps failing (seen in
  Canada): a block with no stand-in photo waited for its photo for as long as the service failed; it now goes after
  8 seconds and gets its photo when it comes.
- Faster first visits: road tiles no longer wait for OpenStreetMap's picnic-table data (about 26 MB on the first
  download); the tables come with the tile's next build once that data is in.
- Reduced the chance on Windows of the 3D models from 3dmr.eu, baked area packs and the update download failing with
  "certificate has expired": they now use Windows' own certificate check like the app's other downloads.
- Reduced the chance of the ground flashing plain brown for a moment at speed: a block taken before its photo was
  ready waited for that photo behind other messages from the world server (the last development builds); it now
  gets it at once.
- **Cache size limit and "Clear cache"**: the limit in the settings now counts the app's own built caches too (saved
  road tiles, road plans, the sea, road-width, lidar and tree data, the map data mirror), and "Clear cache" clears
  them, keeping only what was used in the last 10 minutes around you (before, it kept everything used since the app
  started, so after a long drive it cleared almost nothing). The cache folder should stay near the size you set (a
  player's was 25 GB with a 20 GB limit).
- Reduced the chance of holds for terrain growing over a long drive (even at low speed): the game's handling of the
  world server's messages, spread over frames in the last development builds, now takes the terrain's messages at once
  and never lets a backlog of other messages grow.
- **Disk space**: the game's terrain texture cache (`temp/art/terrainmaterialcache` in the game's user folder) no
  longer fills up with old ground photos. Each block's quick stand-in and earlier versions of its photo left a 5-22 MB
  file behind for good, and a long session at speed could leave many gigabytes. If that folder is over 5 GB, the app
  clears it once when it starts (the game simply rebuilds what it needs, which can take a few extra seconds the next
  time a map loads).
- Driving should be smoother and faster where there are many trees around. The tree updates could take ~10 ms every third
  frame once a few thousand tree tiles were loaded, and every road graph update made all of them be looked at
  again, so new trees could also fall behind. In a test drive through Los Angeles the game went from ~55-60 to
  ~78-87 fps at 45 mph, and trees filled in about four times faster.
- Should fix a freeze of several seconds about 10 minutes into a session after restarting the game: the world
  server cleared out the previous runs' files then, and the game froze while it noticed them going (twice 8.6 s in a
  test). Old runs' files now go before the game starts, or a few at a time while it runs.
- The world server should use less memory on long drives: OpenStreetMap's rail and lane tags are kept about nine
  times smaller (a dense region was ~57 MB in each of the server's processes, now ~6.5 MB), which should help Steam
  Decks and other 16 GB machines most.
- First visits should do a little less duplicate work: map data a few road tiles ask for at once is now loaded
  once (thanks PaperboyNZ, #676), and two server processes no longer both download the same piece of a map data
  file (thanks redthepro, #693).
- Reduced the chance of a distant building or bridge piece showing the wrong shape after a teleport or a reconnect:
  a cancelled tile's worker could still be writing its pooled shape file when that file was handed to another tile
  (thanks redthepro, #693).
- The app should clean up after itself more reliably when the game fails to start or closes: the world server is
  waited for before the game starts, and the processes the app started are stopped (thanks redthepro, #693).
- Multiplayer should cope better with bad or stale positions: players' coordinates are checked before use, the date
  line is handled, and a player who left no longer leaves their old position behind for the next one with the same
  id (thanks redthepro, #693).
- Roads in France and Norway should keep their surveyed heights where a neighbouring piece of the survey data is
  broken (thanks redthepro, #693).
- The update notice now only offers a release once it has actually been published (thanks redthepro, #693).
- Reduced the chance of a bridge dipping to the foot of its embankment or climbing high over it where the map's bridge
  ends part-way down the slope (thanks mitzracing, #694), and of a road under a short bridge running over a hump or
  through a long trench where the elevation data keeps the deck as ground (thanks mitzracing, #698).
- Reduced the chance of a trench across a wide main road where a track or small street joins it (thanks
  ydrftgyhujiok, #682).
- Fewer rural roads drawn as town streets because of a few map points near a farm or a petrol station (thanks
  wyo-backroads, #634).
- Smoother joins where a road meets a bridge deck, median barriers kept between two different decks, and fewer
  lake tiles over dry polder land (thanks OmdevShastri, #702).
- Bridge decks should keep their ends on the roads they join and no longer stand metres above a low abutment
  (thanks MihneaTeodorStoica, #630).
- Roads in route relations (numbered routes) should now get their own lane counts and widths from OpenStreetMap
  instead of another road's of the same name, for places loaded after this update (thanks mitzracing, #689).
- Parking stalls are checked against buildings a little faster (thanks trvxoo-glitch, #642).
- Traffic lights and stop signs in left-hand-traffic countries (the UK, Australia, Japan...) now face the drivers
  coming towards them instead of away (thanks trvxoo-glitch, #635, GitHub #595).
- The GPS should now plan again when you turn round and drive back along the route, say you've arrived only at the
  route's end (not with a corner still to go), and ask again for a route that failed instead of pointing in a
  straight line for the rest of the drive; the Go box and the search take OpenStreetMap and Google Maps links; speed
  limits in mph in more countries (several Caribbean and Pacific ones); the EGM2008 gravity download should no longer
  fail with "certificate has expired" on Windows (thanks trvxoo-glitch, #640, GitHub #623, #103, #38, #567).
- Address search now says why it found nothing (refused by the service, busy, offline) instead of always
  "offline?" (thanks trvxoo-glitch, #637, GitHub #602); the world map and its search keep working with no saved or
  recent places, including after deleting the last saved place (thanks MihneaTeodorStoica, #624, GitHub #601).
- The status bar's town, state and country should now show again wherever you drive: they come from Overture Maps'
  boundaries and places data, downloaded once per region (about 2-14 MB, kept with the map data) at low priority,
  instead of an online lookup service (that service had started refusing the app, GitHub #602). Your position is no
  longer sent anywhere for them; the setting is now called "Place names". Out in the countryside, away from any town,
  the bar shows the state and country only.
- Reduced the chance of the app's session folder growing for hours of driving: files of road and far tiles every
  game has dropped are now deleted after two minutes, and leftovers an earlier run left in the cache's trash are
  emptied at the next start (thanks trvxoo-glitch, #672, #640, GitHub #599: 9 GB in two days).
- Reduced the chance on Windows of a map cell losing its OpenStreetMap road details (lanes, widths) when another of
  the app's processes had the same file open (thanks trvxoo-glitch, #673, GitHub #663).
- Pre-caching an area with the world built now reads the US lidar for road heights first, so its road tiles should
  be saved on the first run instead of only after a restart (thanks jonathonbarton, #622).
- Railway bridges over a cutting should no longer dip down its slopes into the road or motorway below: the deck stays
  at the track's level (thanks dejvidku, #606); on the coarse elevation models outside lidar areas, a street's dip
  under a bridge should stay on that street instead of sinking the streets round it into trenches (thanks
  Lertov2424232, #655).
- Roundabout and island detection is quicker on big road tiles (thanks trvxoo-glitch, #643).
- Reduced the chance of the edge warning and of the car being held at high speed: a block that was already built is
  now taken before the warning would show, and the next block is no longer asked for again and again while it waits.
- Reduced the chance of the edge warning showing above about 130 mph while the ground ahead is on time: the warning
  distance grew with the braking distance until it was past the point where the next block normally takes over,
  so it showed on every block. It now shows only when the next block is late (a test drive at 150 mph through
  Manhattan: from 70 % of the drive to about a quarter). The car is still paused before the edge if the ground
  really runs out.
- Faster loading of places you've visited before: the map data kept on disk for each area is now read as one file
  instead of about 40, about 10 times quicker to open.
- Reduced the chance of roads, trees and street lights not appearing for minutes on a first visit (thanks GitHub
  #663): road tiles waiting their turn in a long queue were taken for a stuck builder after 5 minutes, and the road
  builders were restarted, losing the work in progress.
- Reduced the chance of a game crash right after a teleport: the sound spaces of tunnels and under bridges are now
  kept and reused instead of deleted when their roads unload.
- Faster ground photos where there are many parking lots: painting the lots into a block's photo took over a
  second at the 4096 setting, now about a tenth of that.
- Reduced the chance of a washboard feel on steep roads: the ground under a road rose and fell by about an inch every
  13 ft on grades (mountain passes, steep city streets); the road's slope now carries on smoothly.
- Reduced the chance of small bumps on roads in the mountains: in places with big mountains nearby (the Alps, the
  Rockies) the ground's heights were stored in steps of about 2.5 inches, which made a staircase on every steep road;
  they are now stored in steps half that size wherever the ground allows (most mountain areas).
- Reduced the chance of sudden bumps and dips in hairpin turns on mountain passes (up to about a foot, where one leg
  of the hairpin pulled on the ground of the leg beside it); and roads next to each other at different heights now
  part smoothly instead of with a step.
- Reduced the chance of ramps that don't connect to their bridge: a ramp held at the height of the road beside it
  past its own start or joint, one bridge drawn twice at two heights (one map cell seeing it differently from the
  next), and a ramp starting at the ground under the decks it meets at a junction.
- Reduced the chance of gaps in a bridge's railing, and of its slab bulging out past the road, where one deck goes
  on from another's end at a merge or split.
- Reduced the chance of pale patches and a sawtooth edge on a bridge deck between two carriageways.
- Reduced the chance of trees standing in clumps of near-identical copies, which also put trees on the road beside
  some bridges: each tree crown now gives one tree (about 40 % fewer tree objects in a city, for the same canopy).
- Reduced the chance of street lights, utility poles, street trees and guard rails near the car going missing after
  the BeamNG.Earth app restarts while the game stays open (power line wires were left hanging without their poles).
- Reduced the chance of buildings disappearing after the BeamNG.Earth app restarts while the game stays open (they
  vanished about 10 minutes later, leaving empty building plots).
- Reduced the chance of street trees growing out of buildings (looking like trees on the roofs from the street):
  where a street's mapped sidewalk runs into the houses beside it, no street tree is placed there now.
- Reduced the chance of trees and bushes hanging over or sunk into the steep sides of road cuttings and embankments:
  none is placed where the road's grading reshaped the ground (as real cuttings are cleared).
- Reduced the chance of trees floating over rivers or growing up through bridges: no tree is placed on or right
  beside a bridge deck now.
- **Ships**: museum and moored ships mapped as buildings (USS Constellation and USS Torsk in Baltimore, HMS Belfast,
  the Queen Mary, USS Iowa) are drawn as hulls on the water instead of grey blocks (thanks jonathonbarton, #585).
- **Multiplayer server descriptions**: the BeamNG.Earth tab in BeamMP's server browser now shows each server's own
  description from its ServerConfig.toml, instead of always "The world around ...". Server owners need this release's
  BeamMP server plugin (BeamNG.Earth-BeamMP-Server zip); servers without a description still show where their players are.
- The BeamNG.Earth tab now also shows each server's tags, mods, mod download size, player names and BeamMP version,
  like BeamMP's own list (with the new server plugin).

- Reduced the game log's noise: the hidden water block under the car no longer logs "Texture missing" each move, and the
  big map no longer logs "Could not find spawnpoint object!" for every saved place (thanks Lertov2424232, #542).
- Reduced the chance of a guard rail standing across a road's lanes under a bridge (thanks dejvidku, #572, GitHub #463).
- Reduced the chance of roads by the sea being dug under the water at an underpass (thanks dejvidku, #570; #515, #518,
  #561).
- Reduced the chance of a power line pylon standing on a road between a divided road's two carriageways (thanks
  dejvidku, #568).
- Reduced the chance of a road under a bridge being dug into a trench where lidar shows it level with the bridge's
  ends (thanks byrnes, #504; Pittsburgh's 28th Street Bridge).
- Reduced the chance of the big map stopping drawing in a multiplayer session with no other players (thanks
  Astel123457, #509).
- **Bridge widths**: a bridge on a divided road is now as wide as that road's carriageway; before, it could be drawn
  half again as wide as the road leading onto it.
- **Smoother width changes**: where a road meets its bridge at another width (a city street's parking lanes end at
  the bridge) or goes on as a road with more or fewer lanes, its lane lines, edge lines, curbs, sidewalks and the
  painted asphalt now widen or narrow gradually over 50 to 300 feet instead of stepping sideways at the joint. Across
  junctions the width changes as before, as on real streets.
- **Fewer stutters at highway speed**: when a block of ground gets its sharper aerial photo a moment after it
  loaded, that swap rebuilds the game's ground textures, a short freeze of its own (around a tenth of a second, more
  on some Windows PCs). Above about 78 mph the sharper photo now waits until you slow down, since the next block
  replaces the ground within seconds anyway. This should take away roughly one stutter per ground block at speed.
- **Linux containers** (GitHub #709): when the app runs inside a container with a home folder of its own (distrobox
  on Bazzite and similar), it now also looks for the game's folder in your real home folder, and picks the one the
  game last ran from, so the mod should reach the game.
- **Fewer stutters in cities with trees and street props**: while driving, new kinds of trees and props (doors,
  hydrants, signs, lamps) now appear one kind per frame instead of many at once. Each new kind makes the game load a
  model, and several in one frame froze it for a quarter second at times on our Windows test PC in Manhattan.
  Street props (doors, hydrants, bins, signs, signals and the like) also load once each instead of up to four times.
- **Ground under bridges**: each bridge's width is now read from the bridge itself. Before, many bridges used another
  bridge's width when the ground under them and their carriageways were shaped, which should look more right now.
  Road plans you already built are made again once.
- **Vehicle swaps**: replacing your car from the vehicle selector no longer keeps sending map updates to the old car's
  navigation screen (each failed call wrote an error line; thousands in a session could fill the game's log).

### Known issues
- **Address search**: photon.komoot.io, the service the map's address search uses, now refuses requests from
  BeamNG.Earth, so search shows "refused". We're replacing it (a fallback search that runs when you press Enter, then
  our own place index) in the next updates.

### Development builds
- Only the newest three development builds are kept on the releases page, so the betas are easier to find.
### Dirt roads and off-road ground
- **Dirt roads are worn now.** A gravel road used to follow the elevation data smoothed over 8 m, so it was as flat as
  a country lane and the only rough surfaces in the world were the main roads' own gentle undulation. A dirt road now
  has what a real one has: potholes (18-32 cm deep, 3-6 m wide), broken patches (a step of 12-22 cm with soft edges)
  and the odd deep pit (30-50 cm), over a soft rise and fall of ±15 cm. They are placed from the road's own position,
  so every process builds the same ones, and no step between two 2 m samples is steeper than 35 cm (56 cm on a
  `highway=track`), so a hole's far side is a slope, not a wall.
- **The main dirt roads stay much smoother**: a `motorway`..`tertiary` road mapped as gravel keeps a fifth of the
  damage of a country lane, and a forest `track` gets two and a half times as much: "on a forest road you cannot even
  get up to speed".
- **A dirt road leans to one side.** It also has a random cross slope, so now the left wheel is in a hole, now the
  right one, changing every 7 / 13 / 27 m, up to ±20 % (30-40 cm across a 3.5 m track). It fades out at the ends, so a
  junction joins level across.
- **Rougher land off the roads (optional, off for now)**: a soft, world-locked value noise at 9 / 4.5 / 2.4 m, about
  0.35 m standard deviation, wherever the ground is sampled. Turn it on with `BNE_TERRAIN_BUMPS=on`; it stays off by
  default until it is faster and kept out of towns, water and building sites.
- All of it is tunable: `BNE_DIRT_BUMP` (damage strength, 0 off), `BNE_DIRT_MAJOR` / `BNE_DIRT_TRACK` (the shares a
  main road and a track get), `BNE_DIRT_TRACK_WAVE` (how much of the soft undulation a track keeps), `BNE_DIRT_BANK`
  (the cross slope, 0 level), `BNE_DIRT_STEP` (the steepest step, m), `BNE_DIRT_SIGMA` (a minor dirt road's smoothing,
  m) and `BNE_TERRAIN_BUMP` (off-road roughness, m, with `BNE_TERRAIN_BUMPS=on`).

## 1.7.3 beta (2026-10-30)

> **Join the TGForever Discord, [discord.gg/tgf](https://discord.gg/tgf), to chat, get help, report bugs or help
> develop the mod.** For help, that includes multiplayer:
> BeamNG.Earth isn't like a normal BeamNG mod (it runs its own app next to the game), so if something isn't working
> with BeamMP, it's almost certainly a BeamNG.Earth problem, not a BeamMP one. Please don't contact the BeamMP team or
> open BeamMP support tickets about it. BeamNG.Earth servers are hidden from players who don't run BeamNG.Earth
> (BeamMP can't install it for them: it needs its own app), so they only show in the BeamNG.Earth tab of BeamMP's
> server browser.

Works with BeamNG.drive 0.40.4.

### Faster world building
- **Much faster at very high speed**: above about 157 mph the next four terrain blocks along your path are built ahead
  (two at a time), their ground photos come once you get there, and the game picks a block that's already built when
  one is close enough. In a 90-second test drive at 500 mph, the game stopped to wait for the ground for a total of 3
  seconds (it was 29 seconds before), and the roads were ready about 0.8 miles ahead of the car (it was 0.25 miles).
- Roads load in the order you'll reach them when driving fast.
- **Roads ready sooner in new places**: the map data downloads use more connections at once and both copies of
  Overture's map data (Amazon and Azure), and the OpenStreetMap road details (lanes, widths) are unpacked once per area
  instead of once per map square. In a test in York the roads around the car were all there after 35 seconds instead
  of 50-58.
- **New places are ready sooner**: the map data a new area needs (roads, buildings for the street widths, water for
  the sea floor) is now fetched side by side instead of one piece after another, and work several parts of the app
  repeated for every map square is done once per area. On a Steam Deck, terrain blocks now arrive in about 2 seconds
  instead of 3 to 15 while driving into new places.
- **Distant land outside the US fills about twice as fast** on a first visit.
- Road tiles build a little faster (thanks iknlm, #473).
- **Steam Deck and slower PCs keep up better when driving fast**: the app's main loop no longer spends a third of its
  time working out which tiles are near the car, and on small machines ground photos for the blocks ahead are drawn
  only once you get there from 78 mph up. In tests at 77-87 mph on a Steam Deck the roads were much further ahead.
- **Frame pacing costs less**: Even frame pacing now holds frames to a lower target, about a seventh of the frame rate
  instead of a quarter in a city drive, with the same steady game speed.
- Ground photos are packed for the game faster, on the graphics card where the app already uses it (Linux and the
  Steam Deck), leaving more of the processor for building the world.
- Reduced the chance of the roads and buildings never loading on Windows ("the road workers may be stuck", #435): a
  lock file left behind could make the app's processes wait up to 3 minutes each (thanks OmdevShastri for tracking
  it down in #481).
- The app uses about a quarter less memory on Linux, Proton and the Steam Deck.

### Development builds
- **Development builds**: every change to the development branch is now published as a GitHub pre-release (for
  example 1.7.2-beta.dev.37), with a warning that it has not been thoroughly tested. A development build says so in
  game, and its update check offers the next development build; the betas keep offering only betas.

### Fixed
- Reduced the chance of a multi-second freeze a few minutes after starting, when the app cleaned up an earlier session's
  files.
- Reduced the chance of the ground flashing green or brown when driving fast (#548): above 157 mph, ground whose
  aerial photo isn't ready yet now gets a quick photo first instead of the plain base. It reuses the ground you've
  just driven over, so ground already on screen should keep its look, with lower-detail imagery only at the new edge
  and the painted roads drawn in. The full photo still replaces it a moment later. Below 157 mph the ground waits for
  its full photo for up to 2.5 seconds, then takes the quick photo too. This should reduce the pauses at the edge of
  the ground in big cities, where one slow photo used to hold up the blocks after it.
- Reduced the chance of the GPU crashes ("device hung" / TDR) about a minute after loading the map in 1.7.2 (#535): far
  trees no longer change colour with the seasons.

## 1.7.2 beta (2026-10-29)

> **Join the TGForever Discord, [discord.gg/tgf](https://discord.gg/tgf), to chat, get help, report bugs or help
> develop the mod.** For help, that includes multiplayer:
> BeamNG.Earth isn't like a normal BeamNG mod (it runs its own app next to the game), so if something isn't working
> with BeamMP, it's almost certainly a BeamNG.Earth problem, not a BeamMP one. Please don't contact the BeamMP team or
> open BeamMP support tickets about it. BeamNG.Earth servers are hidden from players who don't run BeamNG.Earth
> (BeamMP can't install it for them: it needs its own app), so they only show in the BeamNG.Earth tab of BeamMP's
> server browser.

Works with BeamNG.drive 0.40.4.

### New
- **See what's downloaded on the map**: Layers > Cache colours the map by what is on your disk (some data, the far
  view's data, or everything needed to drive there), with views for elevation, aerial photos and map data, and
  **World built**: where the terrain, far view, roads and buildings are already generated and kept on disk.
- **Pre-cache an area**: drag a box on the map (the Pre-cache area button or Shift+drag) to download every bit of
  elevation, aerial photo and map data it needs, with the size, download and time shown first. It downloads in the
  background when the game isn't loading anything, picks up where it left off after a restart, and Clear cache keeps
  your pre-cached areas.
- **Pre-cache a GPS route**: Pre-cache route on the map's GPS box downloads everything along the planned route (a quarter
  mile to 2 miles each side) the same way as a pre-cached area, starting from the route's start, and keeps it.
- **Build the world ahead**: tick "Build the world too" when pre-caching an area or a route (up to 155 square miles) and
  its roads, sidewalks, bridges, buildings and street furniture are built in the background as well, so arriving
  there is much faster (Annapolis: the roads round the car were ready 4 seconds after a teleport instead of 23).
  After a BeamNG.Earth update they are built again in the background.
- **Download along the GPS route** (Settings > Storage): what a planned route downloads ahead by itself: the next 12
  miles (as before), the whole route (up to 300 miles), or nothing.
- **Players list on the map in multiplayer**: follow another player, show everyone, or set the GPS to them (thanks
  iambobab, #459).
- **Teleport without a car**: with no car the free camera goes to the place, and Go waits for the ground to load
  (thanks iambobab, #460).

### Improved
- The download cache's size limit (Settings > Storage) is now typed in GB (any size; 0 for no limit) instead of
  picked from a list.
- **Steadier game speed**: the game's time no longer speeds up and slows down as much while the world loads around
  you. A new setting, **Even frame pacing** (Graphics, on by default), keeps the time between frames steady, which
  costs up to about a tenth of your frame rate; turn it off for the highest frame rate. It stays off below 30 fps.
  Some of the mod's own work each frame was also cut (the far buildings' checks, new tree groups made while driving).
- **Smoother, faster rebases** (the world's origin moving with you every 9 miles): roads, buildings, bridges,
  street furniture and trees no longer disappear and get rebuilt around you; they are built once per place, kept,
  and only the road surface is laid again (Fells Point: the roads within 300 m exact again after 0.4 s instead of
  2.2 s, about 6x less work; Los Angeles 1.3 s instead of 4.7 s). Teleporting near a place you visited reuses it too.
- **Faster far view after a rebase or teleport**: the aerial photos' shadow removal, colour matching and tone are
  now done once per photo tile and kept on disk, so the far view's ground no longer redoes them for every new
  origin (Kern River: the far view ready after a rebase in 8.7 s instead of 11.8 s, with about a quarter less
  CPU; first visits are a bit faster too). It uses up to about 60 MB of the download cache per place.
- Building colours, roofs and all-way stops are now chosen from each building's and junction's own map data, so they
  stay the same wherever you start from (some buildings and junctions look different once).
- **Bridges and tunnels at their real heights where measured data exists**: in the US, bridge decks follow the USGS
  lidar survey of the bridge itself (the LA Four Level's ramps came out within about 2 inches of the survey, from
  about 2.5 ft off); in France (IGN BD TOPO) and Norway (the national road database), bridges, tunnels and roads on
  coarse terrain take the countries' own measured road heights (the Millau viaduct within an inch, from about 8 ft).
  Elsewhere bridges are worked out from the terrain as before.

### Fixed
- Reduced the chance of speed-limit and highway signs appearing only when you are right next to them while driving:
  they now come as soon as the roads under them are in (about 700 m ahead instead of about 300).
- Turn arrows painted on the road now show the arrow the right way up (with game 0.40 straight-ahead lanes showed an
  upside-down "EXIT" instead).
- Reduced the chance of a freeway exit sign standing in a street's lane where an exit ramp comes down (Baltimore's
  Guilford Avenue exit), and made one-destination exit signs their real size (they stood about 20 ft tall).
- Reduced the chance of rivers that run underground in pipes being drawn as open water and carved into the ground
  (thanks iknlm, #474).
- Reduced the chance of large roundabouts getting a too-small island, entry stubs, or the aerial photo's road showing
  through the island (thanks soifaxa, #468).
- Reduced the chance of sidewalks, street lamps and stone bridge walls on rural divided highways (thanks
  wyo-backroads, #458).
- Reduced the chance of traffic cars being respawned again and again in a loop (thanks OmdevShastri, #493).
- Reduced the chance of far-away trees staying summer green while the trees near you have their autumn colours: the
  flat far versions of oaks, beeches, birches and aspens now take the season's colours too.
- Reduced the chance of elevated ramps and viaduct stretches the map marks as ground being drawn at street level in
  the US: the lidar survey along them decides (the Springfield Interchange: no more ramps under 15 ft over a road,
  the Backlick Road bridge with its real clearance).
- Reduced the chance of autodrive and traffic driving a few feet off their lanes where a ramp joins a motorway.
- Reduced the chance of a hole or the end of a bridge wall in your way where a street leaves a bridge at an angle
  (Charles Street over I-83 in Baltimore): such junctions get a paved pad with a railing only over the drop.
- Reduced the chance of a viaduct ending in a drop to the street where the map starts a branch a few feet off its
  split (Baltimore's Jones Falls Expressway had a 26 ft drop across the lanes; the Springfield Interchange a 44 ft
  step), and of short stretches between two bridges being drawn at street level.
- Reduced the chance of autodrive and traffic swerving or running off the road right after the world's origin moves
  (every 9 miles): the AI's road map now moves with the world at once.
- Reduced the chance of other players' cars in multiplayer standing a few yards off the road on high ground when
  your world origins are far apart.

Questions, bugs or just want to chat? Join the TGForever Discord: https://discord.gg/tgf

## 1.7.1 beta (2026-10-29)

> **Join the TGForever Discord, [discord.gg/tgf](https://discord.gg/tgf), to chat, get help, report bugs or help
> develop the mod.** For help, that includes multiplayer:
> BeamNG.Earth isn't like a normal BeamNG mod (it runs its own app next to the game), so if something isn't working
> with BeamMP, it's almost certainly a BeamNG.Earth problem, not a BeamMP one. Please don't contact the BeamMP team or
> open BeamMP support tickets about it. BeamNG.Earth servers are hidden from players who don't run BeamNG.Earth
> (BeamMP can't install it for them: it needs its own app), so they only show in the BeamNG.Earth tab of BeamMP's
> server browser.

Works with BeamNG.drive 0.40.3.

### New
- **Settings in a tab of their own in the pause menu** (next to BeamMP's), in the game's own style, every page listed
  down the side: Graphics, World, Interface, Multiplayer, Storage, Feedback, About, Developer.
- **Quality presets and many more graphics settings**: Low / Medium / High / Ultra presets, plus an **Extreme**
  preset that puts everything at its highest out to the real horizon (for strong PCs; never picked for you). New
  settings: terrain detail (how far out the distant ground stays finely detailed), ground photo (1024 /
  2048 / 4096, from the next level load), tree density and tree draw distance, building draw distance, object detail
  (how far out models keep their finest detail, in BeamNG.Earth only; your game's own setting comes back when you
  leave), grass draw distance, and the view distance. The first start picks a preset for your hardware (Medium on a
  Steam Deck); settings you changed before are kept.
- **What loads around you reaches the same distance in every direction**: roads, trees and buildings used to load in
  a square around the car, so they reached farther towards its corners; they now load in a circle.
- **Guard rails** (MAKAKAIglitch's pull request #205): guard rails mapped in OpenStreetMap are placed as the game's own
  metal rail sections, following the road's slope, with flared end pieces. Bridges whose edges have mapped rails get
  a low concrete curb with a rail on top instead of the full concrete wall, and rails leading onto a bridge join its rail.
- **Canada** (spacedroogz-max's pull request #206): British Columbia's 10-15 cm aerial photos on the ground around
  Vancouver and Victoria, and the distant terrain across southern Canada lined up with Natural Resources Canada's
  lidar ground, so it no longer stands on the forest tops. The full lidar terrain and tree heights are there too, off
  by default for now (they made first visits about a minute slower).
- **Parking lots** (AnthonyGraceffa's pull request #442): mapped parking lots are paved in the ground photo and get
  painted stall lines where the parked cars stand.
- **Building colours** (hudsontadams's pull request #167): buildings with a mapped wall or roof colour or material
  (brick, glass, a red roof ...) now show it, part by part.
- **Highway signs on US freeways** (from cody196's contribution): exit signs at 1 mile, 1/2 mile and 1/4 mile and in
  the gore, overhead destination signs with route shields, merge warnings and Interstate mile markers, from the signs
  mapped in OpenStreetMap. Settings > World > Highway signs.
- **Speed-limit signs everywhere**: the posted limit the AI drives, after junctions where it changes, past motorway
  entrances and as reminders; US, Canadian ("MAXIMUM", GitHub #454) and European styles (mph in the UK).
- **Median barriers on divided highways**: concrete walls, cable barriers or steel rails by the median's width and
  the country's practice, open at crossovers and ramps; mapped concrete and cable barriers too.
- **Rounded corners where country roads meet** (from cody196's contribution): the asphalt curves round the corner and
  the gravel edge and edge lines follow it.

### Improved
- **Sharper road edges and ground** (top-down shots of Woodland Park, Colorado): the ground photo under the
  car has twice the pixels per side, with the roads painted into it at about 20 inches a pixel and lined up exactly
  with the road's lines (they sat about 3 ft to the south-west), and roads without
  curbs get a gravel shoulder edge, so their edges are crisp instead of a blurred, stepped band.
- **The road's colour, grip and lines line up**: the asphalt in the ground sat up to about 5 ft to one side of the
  painted lines on some roads, and near one edge the tyres could be on dirt (and dirt's texture showed on the
  asphalt) while still inside the lines. The asphalt's colour and its grip now lie exactly under the road's lines.
- **Road markings by country** (from the national road marking manuals): line colours, widths and dash lengths now
  follow the country (for example the US's 10 ft dashes every 40 ft, Germany's 6 m dashes on country roads, Britain's
  shorter town patterns); US-style yellow left edge lines on divided roads and ramps; rural two-lane roads in the US
  get a broken centre line, town streets a double yellow; dashes are real dashes now, without the grey smear between
  them.
- **Painted gores at freeway exits and entrances**: the wedge where a ramp splits from or joins a freeway is now
  paved, with the wide white lines and the white chevrons pointing at oncoming traffic, as on the real roads.
- **Bridges look and drive like the real ones** (jonathonbarton's PR #409): decks climb smoothly to what they cross
  instead of humping, river bridges hold their real clearance over the water, lift and bascule bridges get their towers
  and control houses, lens trusses span the river, and the parapets are solid concrete barriers.
- **Motorway curves without banking bumps** (wyo-backroads' PR #410, with our fix): banking follows the whole curve.
- **No street lamps along empty rural interstates** (wyo-backroads' PR #404); OpenStreetMap's lit tags are used.
- **Lane counts from the map** (jonathonbarton's PR #405): a street keeps its lanes where one piece of it was mapped
  without a count, and one-way streets join a two-way street on their own side of it.
- **Smoother roads and junctions** (mpsteppe's PRs #289, #290): side roads meet the road they join at its height, and
  mid-size and dirt roads follow fewer small bumps in the elevation data.
- **Gas stations in Japan, and painted lots after a teleport** (FluffyProgramming's PR #401); big stations no longer
  cause a hitch when they appear.
- **Railways still under construction are no longer drawn** (OmdevShastri's PR #392).
- **Country roads the right width**: small rural roads were drawn about 6 ft too wide (measured on official aerial
  photos in Pennsylvania and Colorado); they now match, and in the US they get a centre line without edge lines, as
  most of them have.
- **Turn arrows and ladder crosswalks**: lanes mapped as turn lanes get their arrows before the junction, and US
  crosswalks get the ladder style (the bars with a line along each side).
- **Lane lines follow the map's lanes** where OpenStreetMap maps them: uneven lanes each way move the centre line,
  centre turn lanes get their yellow lines, no-passing stretches get solid lines, and the traffic drives in the
  lanes that are painted.
- **Reduced the chance of a pale strip beside one edge of a road**: where the aerial photo's pavement is wider than
  the mapped road or a little off it, that strip of the photo is now replaced with the ground beside it.
- **Fewer trees on roads and sidewalks** (GitHub #424, #425): trees and bushes keep clear of the road's full drawn
  width (parking lanes included) and of its sidewalks; street trees stand by the curb.
- **Traffic lights no longer light every colour at once** where they don't switch (GitHub #415): those now show dark
  lenses.
- **Office towers at night look like a city at night**: Manhattan's glass towers lit up white from street to roof
  (TGForever Discord). Their windows are now dimmer and about half of them are dark.

### Fixed
- Reduced the chance of concrete retaining walls standing beside country roads in front of natural banks (a low rocky
  bank along US-163 in Utah had a long concrete wall): walls now stand only where the road was actually cut into the
  ground.
- Reduced the chance of the road's painted lines lying a few feet to one side of its asphalt and grip far from where
  you started, on high ground (on US-163 in Utah, 8 miles out at 5,400 ft, they were about 7 ft apart): the lines,
  shorelines, and the positions of cars across a rebase now follow the ground's own positions.
- Reduced the chance of side streets humping up where they meet a road that dips under a bridge (Haven Street,
  Baltimore).
- Reduced the chance of a fixed view distance (the Low preset's 25 miles) being replaced by the horizon's distance
  while driving or flying; switching back to the real horizon now brings the far view back at once.
- Reduced the chance of the game speed seeming to pulse (speeding up and slowing down every fraction of a second) in
  wooded places: the trees' updates no longer run when nothing changed.
- Reduced the collision rebuild cost along railway tracks (the rails and sleepers no longer collide; cars ride on the
  ballast) (from Madderose's contribution).
- Road surfaces no longer cast hidden sun shadows (a little faster rendering) (from Madderose's contribution).
- Reduced the chance of world server processes staying behind after closing on Windows (from Madderose's
  contribution).
- Reduced the chance of autodrive and traffic crawling at 30 km/h on narrow country roads with a higher limit
  (GitHub #451, the Netherlands' 60 km/h roads).
- **Underpasses are open roads under a bridge** (GitHub #450, the A-7 near Málaga; #228, #243, the A7 in
  Germany): the map often marks the road under a highway as a short tunnel, and it was built as a tube in an
  embankment, its vault and openings in the highway's lanes. A short road tunnel (under about 260 ft, counting all of
  its pieces) with little ground over it is now a road under a bridge, as are streets over a railway the map marks
  as a short tunnel (Chicago's streets over the Union Station tracks).
- Reduced the chance of a highway dipping where a longer tunnel runs under it (about 9 ft at a culvert under the A-7
  near Málaga), and of a tunnel's portal ending inside the lanes of a road crossing over it.
- Reduced the chance of a hole in the road just outside a low tunnel's entrance (cars could fall through it),
  depending on which way the entrance faced.
- Reduced the chance of long mountain tunnels being left out because of a lake or stream far above them: the
  Gotthard road tunnel (10.5 miles) has its entrances at Göschenen and Airolo again (TGForever Discord report).
- Reduced the chance of roads still under construction being built as finished ones when the map's road details
  missed them (the Gotthard road tunnel's second bore, due in 2029).
- Reduced the chance of a tunnel entrance standing in the lanes of a road running alongside it (a service gallery's
  arch and mound in the A2's lanes at Göschenen).
- Motorway and main-road tunnels under shallow ground start where the map puts their entrance, as a covered
  concrete section tall enough for trucks, instead of an open cut further in.
- Motorway and main-road tunnels under shallow ground get concrete entrances instead of the stone arches of park
  underpasses.
- Reduced the chance of a street being dug into a walled trench under a railway where only coarse elevation data
  exists (Perm, Russia, GitHub #414): the railway now rises on its embankment and the street stays at grade.
- Reduced the chance of roads and buildings never loading after a road worker stopped answering ("roads & buildings
  0/26"): the worker is restarted and its tiles built again (KyzoFox's pull request #444).
- Reduced the chance of a dirt edge strip across a parking lot's asphalt along its aisles.
- Reduced the chance of a suspension or cable-stayed bridge's tower leg standing in the lanes of the other direction
  (jonathonbarton's pull request #441).
- **Reduced the chance of tunnel entrances blocked by the hillside** (GitHub #403, Malibu Canyon Road's tunnel in
  California): where a road was cut into a cliff right at a tunnel's mouth, wedges of ground stood across the
  opening from the road up to the roof. The ground is now cut away wherever it reaches into the opening. Pittsburgh's
  Fort Pitt Tunnel's upper portal was nearly closed the same way and is open now.
- **Fewer street lamps at interchanges in the countryside** (TGForever Discord): every ramp was lit end to end, even
  out in Wyoming. A ramp out of town now has lamps only where it leaves the highway and where it meets the road at its
  end, as most rural interchanges are lit; ramps in towns and cities stay lit along their length.
- **Smoother banked curves** (TGForever Discord: "a series of bumps where the bank would be"): the map draws a curve
  as straight pieces that turn every few hundred feet, and the bank came and went at each turn. Curves now lean
  evenly from start to end, easing in and out over about 200 ft.
- **Faster first visits on slower connections** (GitHub #241): the ground under the car read the elevation along
  each river and stream one after another, a trip to the elevation server each; it now asks for all of them at once.
  On a Windows PC on Wi-Fi a new town's rivers came in about twice as fast.
- **A slow internet connection is named as such** (GitHub #241): when the map data comes in very slowly, the status
  line says so ("slow internet connection: new places take a few minutes to load") instead of looking stuck.
- **Roads build faster**: the roads, bridges and props around you take about a quarter less computer time to build
  (more of the server's work now runs in its fast native code).
- **Reduced the chance of roads taking minutes on PCs with few cores** (GitHub #412): after a teleport the app lends
  the game's spare cores to the world builder while you wait; driving off ended that at once, even with no roads
  built yet. It now lasts until the roads around you are there (two minutes at most).
- **Fewer city-sized roofs** (GitHub #413): a mapping error drew one "building" over a whole city in Egypt, its
  concrete roof over every street. Footprints larger than any real building (about 0.8 square miles) are now left out.
- **Fewer power-line towers on the road** (TGForever Discord): where a mapped tower sat on a highway's shoulder, the
  tower now stands just off the road.
- **A quieter console** (GitHub #391): "bridge clearance below 6.0 m target" no longer fills the app's window.

Questions, bugs or just want to chat? Join the TGForever Discord: https://discord.gg/tgf

## 1.7.0 beta (2026-10-27)

> **Join the TGForever Discord, [discord.gg/tgf](https://discord.gg/tgf), to chat, get help, report bugs or help
> develop the mod.** For help, that includes multiplayer:
> BeamNG.Earth isn't like a normal BeamNG mod (it runs its own app next to the game), so if something isn't working
> with BeamMP, it's almost certainly a BeamNG.Earth problem, not a BeamMP one. Please don't contact the BeamMP team or
> open BeamMP support tickets about it. BeamNG.Earth servers are hidden from players who don't run BeamNG.Earth
> (BeamMP can't install it for them: it needs its own app), so they only show in the BeamNG.Earth tab of BeamMP's
> server browser.

Works with BeamNG.drive 0.40.3.

### New
- **Where to get help, shown where you'll see it**: the app's window, the BeamMP server's console when it starts and
  both READMEs now say plainly that help with BeamNG.Earth, multiplayer included, is on the TGForever Discord
  (discord.gg/tgf), not from the BeamMP team (BeamNG.Earth isn't like a normal mod: problems with it on BeamMP
  are almost certainly ours), and why BeamNG.Earth servers are hidden from players without BeamNG.Earth.
- **Forest sounds**: wind in the trees and a background sound for the landscape, using the stock
  maps' own ambient sounds: louder and fuller in dense, tall forest, quiet in open land. The set follows the real
  climate zone (a Köppen-Geiger climate map): temperate forest as East Coast USA, oceanic as West Coast USA,
  Mediterranean as Italy, deserts and polar as Utah and Johnson Valley, tropics as Jungle Rock Island.
- **River sounds**: rivers and streams have the stock maps' running-water sound, louder as you get closer (as loud
  as East Coast USA's river at the same distance in testing). Canals, lakes and the sea are quiet for now.
- **Tunnel, bridge and parking garage sounds**: inside a tunnel the outside sounds go quiet and the stock maps' tunnel
  echo is used (in short tunnels and under low arches the outside is only muffled), under bridges and overpasses the
  stock under-bridge echo, and in the parking garages you can drive into the stock parking garage echo. Outside sounds
  fade out over the last stretch before a tunnel's mouth (and back in as you leave) instead of cutting off.
- **Shore sounds**: waves along the coasts and large lakes (a sound in the game's files that no stock map uses).
- **Pump jacks at oil wells**: West Coast USA's animated pump jack, with its engine and squeak sounds, at the oil wells
  OpenStreetMap maps (gas wells and closed wells left out).
- **Night lighting** (GitHub #3): after dusk about half the buildings' windows light up (warm, now and then cool),
  offices and shopfronts glow softly, and gas station forecourts and tunnels are lit. Street lamps glow as points of
  light out to as far as buildings are drawn (about 3 miles), and light the streets in view out to about half a mile
  (the 128 nearest, favouring the ones ahead of you), their light reaching across the street more than behind the
  pole, as real street lamps' does. The distant skyline's windows light up too. In testing at night in a city about 0.1 ms
  a frame on a PC, about 1.3 ms on a Steam Deck (about 38 to 36 fps).
- **More streets have street lamps**: town streets without a mapped sidewalk now have lamps too (before, only about a
  quarter of a Baltimore neighbourhood's streets had any), on the utility poles where the lines run overhead, on lamp
  posts where they are buried. Highways in towns and every ramp get tall lamp posts along their outer edge. The
  spacing follows real practice: in North America the cities' and state DOTs' design standards (about 230-250 ft
  apart on main roads, every other utility pole on side streets, closer in dense city cores), elsewhere the street
  lamps OpenStreetMap maps in European cities (about 100 ft apart, mostly on one side). US states differ as they do in
  real life: the Mountain West and Oklahoma light their side streets sparsely, and California, Oregon, Washington and
  Virginia light their freeways only at the interchanges.
- **Fewer utility poles where power lines are underground**: in countries where most low-voltage lines are buried
  (the Netherlands, the UK, Germany, Denmark and others, in proportion) that share of the roads has no poles and wires;
  town streets there get street lamps instead.
- **A Rocks setting** (GitHub #5, after PR #321 by MihneaTeodorStoica): turn the rocks and boulders off.
- **Satellite map on car navigation screens** (GitHub #44, PR #334 by MihneaTeodorStoica): cars with a navigation
  screen show BeamNG.Earth's satellite map there, turning with the car (Settings > Interface to turn it off).
- **High-voltage power lines and substations from the map**: the transmission lines OpenStreetMap maps now have
  lattice towers at their mapped tower spots with the conductors hung between them (underground cables left out).
  Where a line reaches a mapped substation it ends on the gantries of a switchyard laid out as West Coast USA's (bays of
  gantries, busbars on their supports, breakers, transformers and lightning masts), and the rest of the substation is
  filled with more of them, on gravel behind a chain-link fence.
- **Refinery and power plant sounds**: West Coast USA's refinery machinery sounds inside refineries and petrochemical
  plants, and its power plant sound (quieter) at fuel-burning and nuclear power plants.
- **Rain sound**: rain now has a sound (the game's own rain loop), louder in heavier rain, fading in and out with the
  weather, and quiet inside tunnels.
- **Buildings and bridges much farther away**: a light skyline of buildings out to about 3 miles past the far
  buildings (about 1.4 miles before), and bridge decks out to about 3 miles (they used to vanish past half a mile),
  for a small frame cost (about 8 % in the busiest view tested).
- **The route's elevation profile on the map** (PR #379 by SwissCheese26): a small chart in its own box under the GPS
  box, with where you are on it and the route's total climb and descent (smoothed, so a bridge over a valley is no
  spike, and a flat drive draws flat), **Copy coordinates** on the map's right-click menu, a **Dark** base map, and the local time and
  weather next to the map's title.
- **Banked motorway curves**: motorways, expressways and their ramps now lean into their curves (up to 8 %, more on
  tighter bends), easing in and out over about 60 ft.
- **Railroad crossing gates, lights and signs**: level crossings now have crossbucks, flashing lights or gates (raised),
  the crossbuck in the Americas and the St Andrew's cross elsewhere. In the US they match what the Federal Railroad
  Administration's crossing inventory lists for each crossing; elsewhere they follow the road's size.
- **Old railways look old**: abandoned and disused lines are drawn worn, with weeds or grass in the ballast, rusty
  rails and missing sleepers.
- **BeamMP servers no longer have a sharing port**: shared world building (players near each other splitting the work
  of building the world) has been switched off for a while and stays off for now, so its setting (`G.SHARE_PORT`) and
  the TCP port players had to open for it are gone. Each player's app builds their own world, as before.

### Faster world building
- **Much faster first visits near high-voltage power lines**: each piece of road read the ground under every tower
  of every power line touching it, the whole line, often 60 miles of it. One spot in rural Pennsylvania downloaded
  about 6,500 elevation tiles for its first piece of road (5 minutes); now about 290 (30 seconds).
- **Shorter tree hitches**: the trees' work is spread over frames with a time budget, one new forest object a frame,
  and tree tiles arrive as one flat list of numbers (fewer, shorter garbage collections). In the contributor's tests the
  worst tree frame went from 53-87 ms to 15-17 ms (PRs #318 and #329 by Paul-CodeGH).
- The hidden HUD window no longer builds its view every frame (PR #315 by Paul-CodeGH); railway pieces far from a tile
  are skipped before their heights are looked up (PR #341 by teddante).
- **Faster first visits than 1.6.3**: the elevation is looked up without copying its tiles on every lookup, the road
  levelling (where the ground meets the roads) is about a third quicker, and more of the building code (walls,
  footprints, roof outlines) is native code. In testing on fresh places with empty caches: on a PC (Linz, Austria) the
  first roads came in about 26 s after a teleport instead of 31, and all nearby roads in about 33 s instead of 37; on a
  Steam Deck (Brasov, Romania) the first roads in about 55 s instead of 66, all nearby roads in about 78 s instead of
  89, and everything around you, distant land included, in about 105 s instead of 118.

### Fixes
- **Reduced the chance of sidewalks without collision** (driving in town): a sidewalk's collision is held back while the
  car is on it, so it never turns solid around the wheels, and that held back the whole area's sidewalks whenever the
  car came within about 13 ft of any curb there. Now only a car actually over a sidewalk holds them.
- **The status line says what a data source that is not answering affects**: for example "imagery.nationalmap.gov
  unreachable (detailed US aerial photos (NAIP); coarser photos meanwhile)" instead of the address alone. The new
  [SOURCES.md](SOURCES.md) explains every source the game uses, what it is sent, and what you see while it is down.
- **The map's GPS distance follows the game's units** (GitHub #327): km / m with metric units, mi / ft with imperial.
- **Parked cars follow the game's 'parked vehicles' setting** (GitHub #320, #145): they came even with it off.
- **Linux: hybrid-graphics laptops** start the game on the dedicated GPU, a Flatpak Steam's game starts directly,
  and your Steam launch options are used for the direct start (PR #351 by joshuaeroman).
- **Reduced the chance of no roads or buildings when Overture's index server is down** (GitHub #357): the app now
  carries the map data's file index itself (it was unreachable for about an hour on Oct 26).
- **Reduced the chance of 'Address search unavailable' after the first search** (GitHub #350): the status bar's
  town lookups can no longer shut the search out.
- **Roads still under construction are left out** (GitHub #184) in newly visited places.
- **Reduced the chance of the app stopping with WinError 1392** (GitHub #282): a damaged BeamMP launcher folder now
  only skips multiplayer for that start, with a hint.
- **Reduced the chance of a force-feedback wheel locking fully right after opening the map** (GitHub #284): the map
  no longer touches the steering when it opens.
- **Reduced the chance of a railway lying across the road under a rail bridge** (GitHub #311, #345, #364: New Britain,
  the Netherlands, Calgary's Deerfoot Trail): roads now dip under rail bridges as they do under road overpasses
  (Calgary: about 3-6 ft of room before, about 20 ft now), and a line over a short road underpass mapped only on the
  road gets a bridge (PR #370 by doichoiboi).
- **Reduced the chance of falling through the world after a teleport** (found at a tunnel near Grenoble, GitHub #339):
  a car set down over a hole, or falling fast right after a teleport, is put back on the nearest ground.
- **Reduced the chance of 'stac.overturemaps.org unreachable' and other HTTPS errors on Windows** (GitHub #373, PR #371
  by akariiirl): the app checks certificates with Windows' own certificate store, and ships the Overture map index
  itself.
- **Reduced the chance of bare dirt everywhere on a first visit** (the Harz mountains, GitHub #316): ground that was
  built before the land cover data came is painted again once it is there.
- **Runways are paved end to end** (GitHub #337, Tallinn): the runway itself is now painted into the ground, not
  only its markings.
- **Reduced the chance of a dry riverbed where a tributary joins a river** (GitHub #323, Vitebsk): the bigger
  river keeps its water at the confluence.
- **Bridges and tunnels as wide as their road** (GitHub #378, diagnosed by RiDexSS): decks now use OpenStreetMap's
  lane count and width (a 4-lane bridge in Perm was drawn with one lane each way).
- **More traffic ahead of you on motorways** (GitHub #353): traffic cars leaving the drivable area now come back
  ahead of you when you drive faster than 45 mph, not behind (Albany test drive: about 6 cars within 820 ft ahead
  instead of 2).
- **Reduced the chance of a wall at the start of a bridge** (found on test drives on the New York Thruway): a deck
  no longer climbs steeper than 15 % off its end over lower ground.
- **Smoother main roads where the elevation data is coarse** (GitHub #335): primary roads now get the same long,
  gentle profile as motorways, so a main road across flat forest no longer rides every bump of the 30 m data.
- **Reduced the chance of humps on short overpasses** (PR #374 by wyo-backroads: I-80 over Otto Road, Wyoming):
  short motorway decks no longer crest over the road under them, and that road's dip carries on through its
  junctions.
- **Reduced the chance of crashing at freeway exits on bridges** (found on a test drive: US-101's exit to Mission
  Road over the Los Angeles River): an exit ramp leaving an elevated freeway no longer drops below the freeway while
  still beside it, and it runs down on a fill to the street.
- **Reduced the chance of a sudden step on a road dipping under a bridge** (found on a test drive: US-101 at Los
  Angeles' Union Station): every piece of the world now works out the same dip, and the road there no longer
  crosses phantom tracks.
- **Railways that aren't built yet are no longer drawn**: proposed lines and lines under construction were drawn as
  real track across roads.
- **Smoother level crossings**: the rails now lie level with the road where a railway crosses it (they stood about 2 ft
  over the road at its edge), the track easing down to them over the last 100 ft or so.
- **Reduced the chance of a steep hump where a bridge meets a side road's bridge** (found on a test drive, US-24
  near Buena Vista, Colorado: the deck climbed about 33 ft in 65 ft and flipped the car at 52 mph).
- **Reduced the chance of a road bridge lying on the tracks it crosses** (GitHub #324, Vitebsk): road decks and
  their approach ramps now rise over railways as over roads (Vitebsk: about 7 ft under the rails before, up to
  about 17 ft of room now; a track right at a deck's mapped end can still be tight).
- **Reduced the chance of old cached places after an update**: the app's cache of visited places now notices every
  code change in the packaged app (from PR #368 by cody196).
- **Gas stations**: a shop mapped as a house beside its canopy, canopies that aren't neat rectangles, and stations whose
  pin sits on the road (PR #309 by FluffyProgramming).
- **Reduced the chance of overpasses sitting too low with the road under them dug out** (GitHub #306, BR-343 at
  Teresina): 1.6.3 carries a bridge's deck a few feet onto the next road segment, and that piece was not treated as
  part of the bridge, so the overpass lost its approach ramp on that side (about 15 ft too low there).
- **Reduced the chance of grass and gravel on roads (and their grip gone) on fast first visits** (Discord, mountain
  roads in Japan): the ground under a road is now painted again as soon as its map data arrives, instead of staying
  grass until the ground there was built again for another reason.
- **Reduced the chance of gas stations on the wrong side of the road** (GitHub #308, Rio de Janeiro): a station's lot
  mapped as one big building is now its forecourt with a canopy (it was drawn as a block), a roof counts as a canopy
  only when shaped like one (pumps stood on train tracks under a platform roof), and never one across the street.
- **Reduced the chance of steep drops on interchange ramps** (Dallas' High Five): a ramp held up beside its twin
  dropped back to its own height in a few car lengths where the two parted (35 % over 30 ft); it now comes down at
  most at the 6 % a deck climbs, and a raised joint no longer leaves a short ramp beyond it to drop to the ground
  (Birmingham's Spaghetti Junction: 40 % down a 160 ft ramp, now 6 %).

### Which file do I need?
- **`BeamNG.Earth-1.7.0-beta.exe`: Windows players.** The whole app in one file: run it and it installs the mod into
  BeamNG.drive, starts the world server, BeamMP and the game (Windows may warn about an unknown app: More info > Run
  anyway). Steam must be running.
- **`BeamNG.Earth-1.7.0-beta-x86_64.AppImage`: Linux and Steam Deck players** (on the Deck, in Desktop Mode). Make it
  executable (right-click > Properties, or `chmod +x`) and run it.
- **Joining a BeamMP server with BeamNG.Earth?** Run the app above, then in the game: More > BeamMP, the
  **BeamNG.Earth** category.
- **`BeamNG.Earth-BeamMP-Server-1.7.0-beta.zip`: only for people hosting a BeamMP server** (unzip it into the server's
  folder; see its README). Players don't need it.
- **`Source code (zip)` and `Source code (tar.gz)`: for developers.** Added by GitHub to every release; not needed to
  play.

If you want to talk about this mod with me or other people, join my Discord server, TGForever, at
[discord.gg/tgf](https://discord.gg/tgf) and head to the #beamng-earth channel.

## 1.6.3 beta (2026-10-25)

Works with BeamNG.drive 0.40.3.

### New
- **Places you've been load much faster the next time.** What was built around you (roads, buildings, the levelled
  ground, the distant land and its aerial photos) is kept on disk. A teleport back, starting the game where you left
  it, or driving a road you've driven before uses it instead of building it all again. In testing on a 6-core PC,
  coming back to a city loaded all nearby roads in about 7 seconds instead of 27, and the distant land in about 10
  instead of 35-45. To make that work, the map's centre (after a teleport, and when it moves along with you on a long
  drive) now sits on a fixed grid near you, within about half a mile. The kept places use at most 2 GB; the oldest go
  first.
- **Gas stations with refuelling** (FluffyProgramming, PR #220): real stations with pumps, canopies and forecourts in
  the region's stock style, where the stock refuel prompt fills the tank.
- **Railway lines are real 3D track** (mpsteppe, PR #287): a ballast bed with sleepers and rails you can drive on, rail
  bridges on concrete piers, and the ground cut and filled for the line. Trams, and the rails across roads at level
  crossings, stay drawn in the road.
- **Traffic lights only where the map has them** (mpsteppe, PR #288): no more lights at every town junction of two main
  roads; mapped lights at country junctions too.
- **Sidewalks follow OpenStreetMap's sidewalk tag** where a road has one (mpsteppe, PR #292).
- **GPS routes download ahead** (SwissCheese26, PR #275): the first 12 miles of a planned route's roads, buildings and
  elevation download at low priority, with a progress bar on the map.
- **The map's place names stay visible when zoomed in** past street level (PR #275).
- **Address search and the status bar's town names in the local language** in German-, French- and Italian-speaking
  countries (from PR #275's German names).
- **Bridges span the road under them** with its shoulders and the slopes up to the road above, so the road under runs
  through at its full width instead of between wedges of ground (the Baltimore-Washington Parkway over a local road).
- **Simple buildings first after a teleport:** the town around the car shows as simple buildings within seconds, and
  each street's detailed buildings, trees and props replace them as its roads arrive.
- **"Where you left off" saves your place as you drive** (every minute at most, at teleports, and when the game
  closes), so a restart, or a crash, puts you back where you were.
- **South Asian towns look more like themselves** (OmdevShastri, PR #146): plastered flat-roofed buildings in India,
  Pakistan, Bangladesh, Sri Lanka and Nepal, and local road surface names.
- **European speed limit signs** (cristivasile, PR #195): round km/h signs from 30 to 150 and Germany's end-of-limit
  sign, where limits are posted in km/h.
- **Roads mapped as part of a route relation get their real lanes, width and surface** (Misnik1337, PR #213; GitHub
  #261).
- **Earlier pull requests now in a release:** railway and tram tracks on the ground (Misnik1337, PR #214), divided
  roads' bridges joined across the median (veilednet, PR #207), 20 ft of headroom under overpasses where the ground
  allows (amccoy-crypto, PR #95), and no more curb bulb-outs at every corner (focalfury, PR #216; GitHub #208, #253).
  Thank you all!

The map's road data downloads again once after the update.

### Faster world building
- **Roads and buildings appear sooner on a first visit** (GitHub #241): elevation tiles that don't exist are no longer
  asked for, and on computers with more than 8 CPU threads a place's map data downloads all at once instead of one
  piece after another. In testing on a 16-thread PC, the first roads came 3 to 14 seconds sooner.
- **Less work to build the roads, buildings and levelled ground of a new place.** Much of the road and grading code
  was made faster (a good part of it rewritten as native code), and the server's processes now share what they work
  out about each map area instead of each doing it again. In testing, a busy city's nearby roads took about a third
  less computer time than this morning's build (Baltimore's Penn Station: 24 to 16 seconds of work for 16 road
  pieces), and distant land about half the computer time of the last version.
- **Short teleports are quick too:** a teleport less than about 12 miles away (across town, a saved place nearby) now
  places the car as fast as a long one. In testing in Manhattan the car was placed after about 2 seconds instead of
  26, and the first roads came after 12 seconds instead of 39.
- **Roads, sidewalks and building collision keep up better right after a teleport** on PCs with 12 or more CPU threads
  and 24 GB of memory or more: the world server now builds 4 road pieces at once there (3 with 8 or more threads,
  still 2 on smaller machines). Driving off at 50 mph right after a teleport into Manhattan, the road under the car was
  there after about 6 seconds instead of 15, at the same frame rate.
- **Reduced the chance of roads not loading at all after a few teleports on PCs with few cores** (found on a 6-core
  Windows PC): building the traffic's road network for a new place could keep the world server busy for minutes, and
  the roads, sidewalks and buildings around the car waited behind it.

### Multiplayer
- **BeamNG.Earth servers are a category of BeamMP's own server browser** (search, filters, favorites, details), in
  their own colour, with the official server at the top and each server's country flag.
- **Server owners can set the time and weather for everyone** (the plugin's settings): the real time and weather of
  the place (as before), a fixed or running time of day, and clear, cloudy, rain, storm, snow or fog weather.
- **The app finds a BeamMP launcher you built or put somewhere yourself** more often (a `BeamMP-Launcher` folder in your
  home folder or one folder down, or `~/.local/share`). The install question has a new answer, **Have it already**,
  which opens your system's file window to pick your launcher (or you type its path) and remembers it
  (`--beammp-launcher PATH` does the same). The settings page's **BeamMP launcher** changes it later.
- **No more spawning high above the ground after joining:** the free camera kept its old height next to the other
  players, and a car spawned from it dropped from there.
- **Reduced the chance of another player's car going unstable** (and BeamMP stopping it with an error) when it comes
  back into your world after its player teleported away and back.
- **Fixed an error in other players' cars' damage** when the damage arrived just as their car came back.
- **No more name tags floating on an empty road** where another player's car is hidden.

### Fixes
- **Reduced the chance of ramps and dips where roads meet** (GitHub #266, BR-381 in Brazil): the pieces of a road are
  now smoothed together through a junction, instead of each on its own (they met up to about 7 ft apart on slopes).
- **Reduced the chance of an overpass sitting right on top of the highway under it:** when an overpass can't be raised
  enough on its ramps, the road under it now dips under the bridge, as real roads in a cutting do.
- **Reduced the chance of buildings floating beside roads in cuttings** (idea from hashk014's PR #69): buildings next
  to the road stand on the same shaped ground as the road.
- **Reduced the chance of humps in roads that pass under a bridge** (GitHub #271).
- **Autodrive: reduced the chance of the car stopping and turning around on winding roads** (GitHub #269).
- **Fewer footpaths, bins and hydrants along highways in the middle of nowhere** (GitHub #267, the Nullarbor).
- **Reduced the chance of the car not responding to any controls after closing the map** (GitHub #252).
- **Reduced the chance of a crash on BeamNG 0.40.3 when the window is minimized while driving** (Misnik1337, PR #213):
  the world no longer moves its ground while the game window is minimized.
- **Reduced the chance of freezes of several seconds that keep coming back after using walking mode** (GitHub #240).
- **Reduced the chance of AI traffic, parked cars, traffic lights and far-away cars floating over the road** far from
  where you started: their positions ignored the Earth's curve (up to about 60 ft near the rebase distance). Thanks to
  KyzoFox (PR #112) for finding it.
- **Reduced the chance of truck-shaped "buildings" standing on motorway lanes** (GitHub #239, #246).
- **Reduced the chance of bridge walls standing across a road** where a bridge ends at a junction (GitHub #258).
- **Reduced the chance of boxes on steep bare mountainsides** (GitHub #242, Mount Fuji).
- **Fixed black strips and blocks on the ground in New York City** (GitHub #251).
- **Reduced the chance of the world never loading when its first piece of ground fails** (a damaged download, GitHub
  #286): it is tried again by itself.
- **The minimap's and the navigation app's distance to your destination counts the whole route** (a long trip showed
  only the next 1-2 miles).
- **If the ground under you takes very long to build, the server log now says what it is waiting for** (GitHub #263).
- **Linux: the setting "Start BeamMP with BeamNG.Earth" is now followed** (the app always started BeamMP).
- **Reduced the chance of map data being downloaded again on Windows** when another part of the app was saving the
  same file at that moment.

### Other
- **The map download cache can go on another drive** (GitHub #254): settings page > Download cache > **Cache folder**
  opens your system's folder window (or type or paste the folder), used from the next start. `--cache-dir PATH` when
  starting the app does the same.
- **BeamNG.drive installed outside Steam's libraries** (another launcher, a folder of its own): the app asks where it is
  (your system's folder window, or type the path) and remembers it; `--game-dir PATH` does the same.

### Hosting a BeamMP server
- Update the server zip with this release: it carries the mod your server sends to players. Which list your server is
  on is set in `ServerConfig.toml` as before (`Private = false` with your AuthKey: the BeamNG.Earth category; see the
  server zip's README).

### Which file do I need?
- **`BeamNG.Earth-1.6.3-beta.exe`: Windows players.** The whole app in one file: run it and it installs the mod into
  BeamNG.drive, starts the world server, BeamMP and the game (Windows may warn about an unknown app: More info > Run
  anyway). Steam must be running.
- **`BeamNG.Earth-1.6.3-beta-x86_64.AppImage`: Linux and Steam Deck players** (on the Deck, in Desktop Mode). Make it
  executable (right-click > Properties, or `chmod +x`) and run it.
- **Joining a BeamMP server with BeamNG.Earth?** Run the app above, then in the game: More > BeamMP, the
  **BeamNG.Earth** category.
- **`BeamNG.Earth-BeamMP-Server-1.6.3-beta.zip`: only for people hosting a BeamMP server** (unzip it into the server's
  folder; see its README). Players don't need it.
- **`Source code (zip)` and `Source code (tar.gz)`: for developers.** Added by GitHub to every release; not needed to
  play.

If you want to talk about this mod with me or other people, join my Discord server at
[discord.gg/tgf](https://discord.gg/tgf) and head to the #beamng-earth channel.

## 1.6.2 beta (2026-10-24)

Works with BeamNG.drive 0.40.3.

### Multiplayer
- **Find BeamNG.Earth servers in BeamMP's server browser.** Main menu > More > BeamMP has a new **BeamNG.Earth** tab:
  the servers running BeamNG.Earth, with their players and a Join button. They only show there, for players who have
  BeamNG.Earth: they no longer appear in BeamMP's normal list.
- **The app starts BeamMP for you.** No more "start the BeamMP launcher first": the BeamNG.Earth app starts BeamMP's
  official launcher (unchanged) with the game. If BeamMP isn't installed, the app asks: **Yes / No / Don't ask again**.
  - **Windows:** Yes downloads BeamMP's official launcher from BeamMP's GitHub, checked against the checksum BeamMP
    publishes.
  - **Linux and Steam Deck:** Yes builds BeamMP's launcher on your computer from BeamMP's own source, from the newest
    version that passed BeamMP's own tests (about a minute on a Steam Deck; it needs podman or docker, which SteamOS
    already has).
  - A new setting, **Start BeamMP with BeamNG.Earth** (Pause menu > Mods > BeamNG.Earth, Multiplayer), turns this off
    or back on.
- **BeamNG.Earth stays on after you leave a server.** Joining a BeamMP server switches your other mods off, and leaving
  left BeamNG.Earth switched off until the game was restarted.
- **Crash damage shows on the other players' screens, dents included.** With BeamNG 0.40, BeamMP's full damage
  message failed before it was sent, so other players only saw the parts that broke off. Now a crash you watch keeps
  the damage your own game worked out, and a car that crashed out of your sight takes on its owner's damage once, as it
  comes within about 0.6 miles: the broken parts at once, the dents growing in over a second. The damage message is
  about 6 times smaller than BeamMP's own. In testing with three players, copies of crashed cars ended within 0-24
  broken beams of the owner's car (they had been 16-120 off, or showed no damage). A car repaired or reset while far
  from you no longer comes back as a wreck.
- **Reduced the chance of your car vanishing in multiplayer.** Right after a spawn or a teleport, the guard that stops
  you driving off the edge of the ground could hold the car and let it go every frame, and BeamMP hides a held car.
  The mod now also holds your car without switching it off, so it stays visible.
- **Reduced the chance of other players' cars glitching or being removed** after one of you teleports across the world
  and back: position updates with broken numbers, and the last updates from where they were, are now ignored, and
  their car shows again only once there is ground under it.
- **Reduced the chance of other players' cars looking like they float, and of bumpy ground under them,** when they are
  far from you: cars beyond your drivable ground now hover where their owner says they are instead of falling.
- **Reduced the chance of long freezes on Windows when other cars are far away** (multiplayer, and AI traffic). The
  ground built under far cars is now many small pieces: Windows took 4-26 seconds to take in one big piece, and takes a
  fraction of a second for the same ground in pieces.
- **Shared world building is turned off for now:** each player builds their own world again. Cars still show in the
  right place.

### Smoother driving
- **Fewer stutters while driving** (all systems, most on Windows and the Steam Deck). Each time the drivable ground
  moved along with you, the game redrew all of the sun's shadows, which took up to 1/6 s on a Steam Deck; the ground
  no longer triggers that. In testing, shadow stutters on a Windows PC highway drive went from 14 to none, and on a
  Steam Deck city drive from 34 to 18.
- **Fewer stutters while driving on Windows.** The game's first look at each new file the world server writes (a piece
  of road, trees, distant land) could hold a frame, up to half a second. In testing on a 6-minute highway drive with
  DirectX 11, frames slower than 1/10 s went from 15 to 6 and frames slower than 1/30 s from 192 to 126.
- **Fewer stutters from parked cars.** The parking spot list was rebuilt every couple of seconds from every spot within
  about half a mile, up to 1/10 s near big parking lots; it now keeps only the nearest spots. In testing on a highway
  past Phoenix, frames held up by it went from about 25 to 1 in 4 minutes.
- **Reduced the chance of the distant land stopping to load on Windows** ("distant land 5/514"): its workers ran at
  Windows' lowest priority and got no CPU time while the other workers were busy.
- **Reduced the chance of the ground at your start point staying unfinished** (no aerial photo, sand showing through
  the road) until you drove off.

### Windows
- **Fixed starting the game with DirectX 12 from the app** (`--gfx dx12`: "There is no valid rendering device
  available").
- **Steam Controller works on Windows** (GitHub #218): the app starts the game through Steam, so Steam Input and the
  overlay reach it.
- **Reduced the chance of the world server staying open after the game closed** when the game took long to start.
- **Reduced the chance of a piece of distant land failing** when two of the world server's processes used the same
  downloaded photo at once.

### Roads
- **Reduced the chance of missing road pieces near long bridges and tunnels** (all systems): in testing, a downtown
  Chicago piece failed in 7 of 10 tries; now in none.

### Hosting a BeamMP server
- **Which list your server is on** is set in `ServerConfig.toml`: `Private = false` with your AuthKey puts it on the
  BeamNG.Earth list only (the plugin keeps it off BeamMP's own list); `Private = true`, or no AuthKey, keeps it off
  both, and players join with Direct Connect. See the server zip's README. Update the server zip with each release:
  it carries the mod your server sends to players.

### Which file do I need?
- **`BeamNG.Earth-1.6.2-beta.exe`: Windows players.** The whole app in one file: run it and it installs the mod into
  BeamNG.drive, starts the world server, BeamMP and the game (Windows may warn about an unknown app: More info > Run
  anyway). Steam must be running.
- **`BeamNG.Earth-1.6.2-beta-x86_64.AppImage`: Linux and Steam Deck players** (on the Deck, in Desktop Mode). The same
  app for Linux: make it executable (right-click > Properties, or `chmod +x`) and run it.
- **Joining a BeamMP server with BeamNG.Earth?** Run the app above, then in the game: More > BeamMP, the
  **BeamNG.Earth** tab.
- **`BeamNG.Earth-BeamMP-Server-1.6.2-beta.zip`: only for people hosting a BeamMP server** (unzip it into the server's
  folder; see its README). Players don't need it.
- **`Source code (zip)` and `Source code (tar.gz)`: for developers.** Added by GitHub to every release; not needed to
  play.

If you want to talk about this mod with me or other people, join my Discord server at
[discord.gg/tgf](https://discord.gg/tgf) and head to the #beamng-earth channel.

## 1.6.1 beta (2026-10-23)

Works with BeamNG.drive 0.40.3.

### Smoother driving
- **Reduced the chance of hitches on Windows when the ground moves with you.** Each time the ground under the car moved
  to its next piece, Windows rebuilt the ground's textures a second time. In testing on a Steam Deck, that frame got
  about 30 % shorter without it (a player's GTX 1060 showed 0.25-0.34 s frames there).
- **Reduced the chance of freezes in new places on Windows.** The world server's graphics card work added in 1.6.0
  (colour matching and texture compression) is off by default on Windows for now, as in 1.5.5, and the world server
  keeps to its own CPU cores while the game has the others, as on Linux (from KyzoFox's PR #112).
- **Reduced the chance of stutters while driving.** The traffic map, parked cars and collision updates no longer pile
  into the same frame as the road and building loading. In testing on a Steam Deck in Baltimore, frames slower than
  1/10 s went from 10-12 to 4 on the same 2.4-mile drive.
- **Fewer stutters from the ground moving under you in town.** The drivable ground moves ahead in longer steps at
  town speeds (about 4 times a mile instead of 8-12).
- **New ground is ready sooner while driving.** The aerial photo under each new piece of ground, the slowest part of
  building it, is made about 25 % faster on a Steam Deck and about twice as fast on a desktop, with the same result.
- **Better at very high speed.** Above about 157 mph a new piece of ground no longer waits for its aerial photo; the
  photo follows a moment later. In testing on a Steam Deck at 600 mph, the waits for the ground went from 11 a minute
  (7.6 s) to 4 (1.2 s).

### Faster loading
- **Faster teleports to new places.** On a first visit the car is placed in about 4 seconds on a Steam Deck (it took
  23-32 seconds); the roads are painted into the ground's photo a few seconds later.
- **Less downloading and less CPU on a first visit.** The world server's helper processes no longer download the same
  map data at the same time or work out the same roads' levelling. In testing, a first visit to Spokane downloaded
  about 260 MB instead of 400 MB, and a teleport on a Steam Deck used about 35 % less CPU.
- **Trees are placed about 9 times faster** (the same trees), and several other slow parts of the world server now run
  as fast native code.
- **Reduced the chance of very slow loading after many satellite photos in a day** (GitHub #116). In testing on a
  Steam Deck the car was placed in 10-11 seconds instead of 37.
- **Aerial photos in the US download faster:** more are fetched from the USGS at once.

### Loading line and minimap
- **A clearer loading line.** It shows the moment you teleport (F7 included), on its own line under the place name,
  with each part and its progress: the ground, roads & buildings, trees and the distant land. It stays until
  everything around you is in, including the ground's final photo with the roads painted in.
- **The minimap shows your Earth coordinates** (latitude and longitude) above it, instead of the town.

### Multiplayer (BeamMP)
- **Reduced the chance of multiplayer freezing.** While the ground under you was still loading (after a teleport, or
  BeamMP's teleport to a player), the mod paused the game, which in BeamMP froze every car on your screen, the other
  players' too. Now only your own car waits.
- **Reduced the chance of a freeze when players join.** Every join sent the full damage state of every nearby car to
  everyone, undamaged ones too; now only damaged cars' state is sent.
- **Another player's car you removed stays removed** (it came back at once with BeamMP's "Trying to respawn" notice).
- **The server picks the sharing port.** The TCP port players reach each other on to share world building (47621)
  is set at the top of the server plugin's `main.lua` (`G.SHARE_PORT`); every player who joins gets it.
- **Shared world building stays consistent:** a helper building for another player builds the roads the same way that
  player's game does (from hashk014's PR #187).

### Fixes
- **Reduced the chance of roads and water missing in new places.** 1.5.5 and 1.6.0 came with a newer version of a
  library the world server reads map data with, and on a first visit some of its reads came out corrupted, so those
  areas lost their road details or their water. This version goes back to the one 1.5.4 used.
- **Reduced the chance of roads missing their lane counts and widths for good** when the OpenStreetMap road details
  could not be fetched ahead of time; they are now fetched again when the area is needed.
- **Reduced the chance of the autodrive getting stuck** (GitHub #180). On divided roads its next target could fall on
  the other side of the highway, and the car tried to turn around and crawled at 4 mph. Targets now stay on the car's
  own side, and a car that stops making progress plans its path again, then is put back on the road ahead.
- **The download cache keeps to its size limit.** Several of its folders grew outside it, run after run (35 GB on a
  test machine set to 20 GB); they are now trimmed when the world server starts, without stalling the ground's
  building.
- **The mod loads in a game that was already running.** When the BeamNG.Earth app starts while the game runs (started
  by the BeamMP launcher, for example) and the mod was just installed, updated or turned back on, the app has the game
  reload its Lua, so the mod loads without restarting the game; a level that was open is started again.

### For bug reports
- **A log that helps us find what's slow.** The world server's log (`server.log` in the `beamng-earth\logs` folder)
  now also records your computer and graphics settings, every hitch and frame-rate drop in the game with where it
  happened, how fast you were going and what was loading, and a summary every minute. If something stutters or
  freezes, send us that file right after it happens.

### Which file do I need?
- **`BeamNG.Earth-1.6.1-beta.exe`: Windows players.** The whole app in one file: run it and it installs the mod into
  BeamNG.drive, starts the world server and starts the game (Windows may warn about an unknown app: More info > Run
  anyway). Steam must be running.
- **`BeamNG.Earth-1.6.1-beta-x86_64.AppImage`: Linux and Steam Deck players** (on the Deck, in Desktop Mode). The same
  app for Linux: make it executable (right-click > Properties, or `chmod +x`) and run it.
- **Joining a BeamMP server with BeamNG.Earth?** You need the app above (the same version as the server's). The best
  way: start the **BeamMP launcher first** and wait until the game has fully started, **then** start the BeamNG.Earth
  app, then join a server running the BeamMP.Earth plugin (the [Discord](https://discord.gg/tgf) has the IPs).
- **`BeamNG.Earth-BeamMP-Server-1.6.1-beta.zip`: only for people hosting a BeamMP server.** The drop-in server
  package (unzip it into the BeamMP server's folder, see the README's Multiplayer section). Players joining a server
  don't need it: they run the app above.
- **`Source code (zip)` and `Source code (tar.gz)`: for developers.** Added by GitHub to every release: the project's
  code as it was for this version, the same files in two archive formats (zip for Windows, tar.gz for Linux and
  macOS). Only needed to read or change the code, or to run from source (`install.py`, then `start.py`); not needed to
  play.

If you want to talk about this mod with me or other people, join my Discord server at
[discord.gg/tgf](https://discord.gg/tgf) and head to the #beamng-earth channel.

## 1.6.0 beta (2026-10-23)

Works with BeamNG.drive 0.40.3.

### Multiplayer (BeamMP, in testing)
- **Want to play together? Join the [Discord](https://discord.gg/tgf) to get an IP to join a BeamMP.Earth server.**
- **BeamNG.Earth on BeamMP servers.** A server runs it from the drop-in server package (see the README). Every player needs the BeamNG.Earth app running; a player who joins is sent to where the others are, and each player's car shows in the right place in everyone's world (within a few centimetres in testing), with its dents. Players far apart don't see each other's cars until they meet.
- **Players near each other share the work of building the world.** Players close together use one shared world origin, and each piece of distant landscape is built once by one of them and sent to the others; a player far from everyone builds their own, and faster computers take a bigger share. In testing, a Steam Deck joining a desktop that had already loaded the area got most of its distant landscape from it (69 seconds instead of 110-150). Over the internet this needs TCP port 47621 open; otherwise each player builds their own.
- **Other players on the world map**, as green arrows with their names.
- **Reduced the chance of other players' cars showing as dark spheres** after one of you teleported far away and back. A car that ended up thousands of miles from your world could break and be removed by the game; far cars are now hidden until they come back, and a removed car comes back once its player is near.
- **Reduced the chance of the BeamNG.Earth level going missing after playing on a BeamMP server.** Joining any BeamMP server turns off your other mods and leaves them off; the BeamNG.Earth launcher now turns BeamNG.Earth back on before the game starts.
- **Your other cars stay where you left them.** A car of yours more than about 1.5 miles away is saved with its damage and taken out, and comes back when you return to it; other cars (yours, AI traffic, other players') now have collision with the roads, buildings and trees around them, not only the car you drive.

### Faster loading
- **Faster teleports to new places.** The car is placed as soon as the ground under it is there, in about 5 seconds on a first visit (it took 30-60 seconds); the levelled roads, walls and river beds are swapped in a little later. The distant landscape of a first visit also loads in about half the time.
- **Your graphics card now takes some of the world server's work** (the colour matching of the aerial photos and the compression of the distant textures), so the server needs much less of your CPU. Without a usable graphics card the server does the same work on the CPU as before.
- **Distant terrain is lighter on your graphics card:** flat land far away is drawn with far fewer triangles (75-85 % fewer over plains and cities, 25-35 % fewer in the mountains), while cliffs keep their full detail.
- **Compute sharing (experimental, for tinkerers):** another computer on your network can build distant landscape for you (see the README). In testing, a Steam Deck with a mini PC and a desktop helping loaded the distant landscape of a first visit in 40-55 seconds instead of 110-150.

### Look
- **Reduced the chance of red and blue stripes over the ground** (GitHub #115). Since 1.5.0 the distant ground could be drawn grey-white with red and neon-blue stripes over it, worst at Low texture quality: the smaller versions of the ground's photo the game uses in the distance were made wrong. They now match the photo (in testing on a Steam Deck, the stripes were gone at the same spot).
- **Roads are now part of the ground** instead of a road surface laid over it: the asphalt, cobbles and gravel are painted into the ground's own texture, with the lane markings, curbs and sidewalks on top. It also ends white diamond shapes that showed on some mountain roads (GitHub #135, the Stelvio Pass).
- **Real lane counts and road widths** from OpenStreetMap where they are mapped (four-lane streets are drawn four lanes wide, with their lane lines).
- **Racetracks are drawn** (GitHub #143): circuits, ovals and pit lanes from OpenStreetMap, with their real banking from the elevation data (in testing: Daytona's 31° turns, the Nürburgring). Roads and tunnels crossing a track no longer cut into it.
- **Sidewalks follow the ground** (from FluffyProgramming's PR #82), and **sett and paving-stone streets stay cobbled, concrete streets are concrete** (from erkinalp's PR #119).
- **Sharper ground in Poland** (the national aerial photos, about 25 cm) and **across northern Europe**, where the national aerial photos were skipped for the ground right around you north of about 47°.
- **Sunken city roads get full-height concrete walls** instead of a 4 m wall with a bare earth cliff above it, and **reduced the chance of white "tents" along walls beside sunken roads.**
- **Reduced the chance of bridges sitting on the road they cross** (GitHub #138, #142): where the elevation data has a short bridge filled in at deck height, the road under it now dips to pass beneath.
- **Reduced the chance of paved areas layered and smeared over each other** (GitHub #127: overlapping ones are paved once) and **of tunnels showing through rivers and harbours** (GitHub #128: tunnels under water are left out).
- **You can drive to the poles.** Teleporting near either pole used to freeze the world server. Antarctica's ice sheet now has its real heights up to the South Pole (2,835 m), and everything past 85 degrees is snow and ice.

### Map and interface
- **Minimap:** the .Earth layout now has BeamNG 0.40's round minimap at the bottom left, with the roads around you and your GPS route; its label shows the town you are in, and its N points to true north.
- **Update now button** (GitHub #140): when a new version is out, the in-game notice can download it for you; the next time you start BeamNG.Earth, even from your old shortcut, the new version starts.
- **Reduced the chance of Autodrive circling on steep roads** (GitHub #131).
- **Wireframe view** (Ctrl+Alt+W): shows the world as triangle edges.

If you want to talk about this mod with me or other people, join my Discord server at [discord.gg/tgf](https://discord.gg/tgf) and head to the #beamng-earth channel.

## 1.5.5 beta (2026-10-22)

Works with BeamNG.drive 0.40.1.

### Smoother driving and loading
- **Less of a pulse in the game's flow while driving.** Each new piece of road or distant landscape that loaded in
  made the game redraw the sun's shadows, many times a second, and the game's clock sped up and slowed down around
  each one. In testing at 80 mph, slow frames went from about 17 a second to about 2.
- **Reduced the chance of freezes of a few seconds after an update.** Updating the mod made the game rebuild every
  ground texture again, one at a time as each new kind of ground came into view (2.5-3 s each). Files that did not
  change now keep their old time.
- **Reduced the chance of a stutter as new ground loads.** Each piece of ground sets its aerial photo before it swaps
  in, so the game rebuilds its ground textures once instead of twice (from Alfao's PR #71; in testing on a desktop,
  the frame where new ground appears went from about 40 ms to about 22 ms).
- **Faster ground loading in cities with short tunnels and underpasses.** Working out where a road passes over an
  underpass's entrance took up to two minutes for one piece of ground in Oslo; it now takes a fraction of a second.
- **Reduced the chance of roads no longer loading for the rest of a session** (GitHub #76, #91). When one of the world
  server's helper processes crashed, the roads and buildings it builds stopped coming while the ground went on
  loading; the server now starts the helper again.
- **Reduced the chance of "Too many open files" errors on Linux** (GitHub #99). The world server now raises its limit
  at start.
- **Reduced the chance of driving onto a bridge or into a tunnel before it is solid on slower computers.** Their
  collision now loads before sidewalks' and buildings' (in testing on a Steam Deck at 80 mph into Phoenix, an overpass
  deck had turned solid only as the car reached it).
- **Reduced the chance of low-detail distant ground showing through the ground around you** (GitHub #46), mostly on
  slower computers at speed.

### Terrain and roads
- **Sharper terrain along roads cut into hills.** The elevation data blurs steep road cuttings into gentle ramps.
  Where the ground rises steeply beside a road, the road now sits in a real cutting with a retaining wall: dry stone
  walls in the mountains and towns, concrete along motorways and major roads, and low stone parapets along the drops
  of mountain roads. Walls stop before tight hairpin bends and are at most about 4 m tall, with the slope above them.
- **More detailed ground where the best elevation data exists** (most of Europe and much of the US): the near terrain
  and the road profiles use elevation tiles twice as detailed as before.
- **Reduced the chance of roads at different heights pulling each other up or down** (GitHub #92). A road beside a
  street in a cutting, or up on a bank, pulled the street's edge up its slope, and sunken roads blended into the
  streets above them; each road now stays level across its own lanes in more places (in testing: Munich's sunken
  McGraw-Graben, a cutting in Pullach). Tight mountain hairpins, such as on the Stelvio Pass, still need work: the
  ground between their levels can still be uneven.
- **Reduced the chance of patches of ground showing through the road** on long mountain roads and highways.
- **Reduced the chance of sidewalks hanging down walls and slopes** beside sunken or raised roads.
- **Motorway ramps should now have one proper lane** (GitHub #107). A ramp took the main road's wide shoulders, so its
  edge lines stood about 1.6 m apart and the traffic AI saw two lanes; ramps now get one 3.7 m lane between narrower
  shoulders.
- **Reduced the chance of a ledge where a ramp leaves an elevated motorway** (I-83 in Baltimore had a step across the
  lanes that stopped cars).
- **Squares and pedestrian areas are paved as they are mapped** (GitHub #70): asphalt, stone setts or brick, and sand
  or gravel ones are left to the aerial photo, where every square used to be red brick. Fountains, lawns and buildings
  inside a square are no longer paved over.
- **Reduced the chance of traffic signal poles standing in the road.** The game's working traffic lights now stand
  where the mod's signal poles do, clear of the lanes and of bridge decks.
- **Reduced the chance of yard fences standing in the street** (GitHub #105). Fence pieces now keep 2 m from every
  road.

### Bridges and tunnels
- **Reduced the chance of crashing into a wall of ground at the end of a bridge** (GitHub #108). Where a street passed
  under a bridge right by its end, the ground at the bridge end was pulled down toward the street, and the deck ended
  at a 2-3 m wall (Meppen, Germany).
- **Reduced the chance of a dip and a step where a bridge meets its road.** On the D1 motorway near Prešov, Slovakia
  the deck sank 3.6 m and met a 1.4 m step, and a car flipped there at 55 mph; the road now keeps its grade to the
  bridge.
- **Cable-stayed and arch bridges are drawn as they stand today** (GitHub #65). The Port Mann Bridge near Vancouver
  was drawn as the arch bridge it replaced in 2012. Stays and arches also keep clear of the lanes.
- **Reduced the chance of bridge walls standing across a road** (GitHub #96), as on the Pitt River Bridge's ramps over
  Lougheed Highway.
- **Reduced the chance of retaining walls standing in the way under a bridge deck** (one went through the Bruce
  Highway's deck in Australia).
- **Twin tunnels share one tube** (GitHub #84). Two carriageways side by side in a tunnel each had their own tube,
  standing through each other's walls and portals.
- **Reduced the chance of ridges or dams across rivers and harbours over underwater tunnels** (found by storm-ace,
  GitHub #85), such as across the Maas in Rotterdam and along Baltimore's Fort McHenry tunnel.

### Water
- **Reduced the chance of water flooding towns and polders in the Netherlands** (GitHub #8, #53). Lakes now keep their
  own level, no higher than the ground round them, and water no longer covers land well below it (in testing at
  Maarssen the streets are dry).
- **Reduced the chance of deep holes in harbours on lakes** (GitHub #45). A harbour or bay on a lake was carved down
  as if it were the sea, with holes nearly 180 m deep along Chicago's lakeshore.

### Buildings and places
- **Reduced the chance of buildings standing across roads** (GitHub #48). Narrow shelters and walkways a road passes
  under are raised over it, and shelters are drawn as low canopies.
- **Reduced the chance of houses standing between a road's two carriageways** (GitHub #90).
- **The pyramids of Giza are drawn as stone pyramids** (GitHub #47), not as large buildings with windows.
- **Grain elevators in small US towns are drawn as plain concrete towers** instead of brick apartment blocks with
  windows.
- **Fewer flat boxes drawn as buildings.** Footprints mapped less than 0.1 m tall (plazas, pads) are left out.
- **Toll plazas show toll booths**, using West Coast USA's toll booth.

### Trees
- **Fewer palm trees where they don't belong** (GitHub #110). Palms are now common only in South Florida, the Rio
  Grande Valley, coastal Southern California and the tropics, and the Southeast's conifers look like pines.
- **Tropical trees' vines and hanging roots are textured again.** They showed as bright orange "no texture" stripes in
  the tropics.

### Traffic
- **Reduced the chance of AI traffic turning around right after it appears** (GitHub #72). In testing in Bathurst,
  Australia: 3 turnarounds in 79 appearances before, none in 129 after.

### Other
- **Fewer "data sources not answering" warnings.** A regional aerial-photo service being down no longer shows the
  warning while the worldwide imagery fills in; ground left with no imagery at all still says so.
- **In-game reports name the release version** (they showed the mod's internal version number).

If you want to talk about this mod with me or other people, join my Discord server at
[discord.gg/tgf](https://discord.gg/tgf) and head to the #beamng-earth channel.

## 1.5.4 beta (2026-10-21)

Works with BeamNG.drive 0.40.

### Level select
- **A new level select.** BeamNG.Earth's card in the freeroam menu shows the whole Earth with its details, and lists
  every saved place as a starting location with its own aerial picture. Places you add, rename or delete show up
  there by themselves.
- **Random location** starts you on a road somewhere in the world.
- **The default places start you on a road.** Some of them used to start you inside a building or on a steep slope.
  Pécs, Hungary is a new default place, and the Kayenta solar plant is no longer one (it stays in your list if you
  have it).

### World map
- **Controller support, laid out like the stock map.** The right stick moves the map, the triggers zoom, A sets the
  GPS marker (press it again to clear it), X teleports, Y turns autodrive on or off and B goes back.
- **Reduced the chance of the car moving while you use the map.** The sticks and triggers no longer drive the car
  behind the map.
- **The credits box no longer covers the Places panel** or the game's info bar.

### Steam Deck and smaller computers
- **BeamNG.Earth can now run on a Steam Deck**, in Game Mode too. The launcher starts the game through Steam's
  runtime, and on computers with less than 20 GB of memory the world server uses smaller caches and fewer helper
  processes.
- **The world should build much faster on a Steam Deck.** In testing at Baltimore, the ground under the car was ready
  about 8 s after a teleport (before: 17.5 s), and everything around it in about 53 s (before: 85 s).
- **Reduced the chance of "Near the edge of the loaded ground" warnings on a Steam Deck.** Each new piece of ground's
  aerial photo is now made by a separate helper process, so the next piece is not held up behind the rest of the
  server's work.
- **The world server uses much less memory.** Street widths, map data and elevation tiles are now shared between its
  processes instead of each keeping its own copy (in testing with the Steam Deck settings: about 1.7 GB, before:
  4.6 GB).

### Driving and loading
- **The world now loads around the camera, not just the car.** With the free camera or a far chase camera, the
  ground, roads, buildings and trees load where you are looking, while collision stays around your car.
- **Roads ahead should load first at high speed** (GitHub #50). Above about 55 mph, road pieces along your path
  come before those beside or behind you.
- **Much smoother driving through dense forest** (GitHub #66). Each piece of the world now shows at most a few
  thousand trees (in testing near Bodø, Norway on a Steam Deck: 1.66 million trees down to 142,000, and about
  32-36 fps instead of 20 while driving).
- **Reduced the chance of a hitch the first time you reach a tunnel, a bridge or a new kind of road or building.**
  The game now sets up BeamNG.Earth's road and building materials while the map loads.
- **The world server uses less of your CPU while driving.** In testing on a desktop, a 4-minute city drive used about
  0.6 of a CPU core on average (before: 1.6).
- **Teleports should finish a little sooner.** In testing, Baltimore was fully loaded about 25 % sooner.
- **Faster loading in open country with very long straight roads**, such as the Bonneville Salt Flats.

### Bridges
- **Reduced the chance of driving into the ground at the end of a bridge.** A straight bridge whose deck rises toward
  its middle could be drawn flat, below the road it meets at the far end, and a deck meeting a steep embankment could
  end in a step.
- **Reduced the chance of falling through a bridge that loads late.** A bridge deck that appeared as you drove up to
  it was kept from turning solid until you had passed it.
- **Reduced the chance of hitting a low overpass** (GitHub #51). The roads leading onto a short bridge over a highway
  are now raised on gentle approach ramps, so the bridge clears the lanes (from KyzoFox's PR #64; in testing, the
  bridge over I-20 near Temple, GA went from about 4.5 m over the lanes to about 10 m).
- **Reduced the chance of a step where a road meets a bridge** whose two ends are at different heights.

### Roads and ground
- **Road surfaces now follow the ground's own shape**, and underpasses no longer block the road above them.
- **Reduced the chance of medians and traffic islands catching a wheel** (GitHub #55). Narrow curbed strips no longer
  fold back over themselves in their collision.
- **Rural motorways** have two lanes each way between paved shoulders (GitHub #43).
- **A bare verge beside roads without sidewalks**, and roads are painted centred and at least their full width.
- **Salt flats, playas and dry lake beds are bare now.** Rocks lie only where the ground slopes, and trees misread
  from bright ground are left out.
- **Fewer cars and trucks drawn as buildings** (GitHub #80). Machine-learned building outlines on public roads are
  left out.
- **Reduced the chance of buildings floating over driveways and loading docks** (GitHub #60: a church in Oklahoma
  City floated 10 m up).

### From contributors (PR #41 by Madderose, PR #64 by KyzoFox)
- **Reduced the chance of a trailer coming off** when the world re-centres around you.
- **Faster handling of large bursts of messages** from the world server, and fewer road pieces casting shadows.
- **Tiles without roads are no longer rebuilt again and again.**

### Other fixes
- **Linux: the launcher no longer mistakes Steam Linux Runtime for Proton** (GitHub #56). With that compatibility
  setting the mod was put into an old Proton folder the game no longer used.
- **Reduced the chance of terrain failing to load on Windows** when the world server's cache files are in use by
  another of its processes (GitHub #67, "Access is denied").
- **The mod now stays out of the way on other maps**, apart from keeping its connection to the world server.
- **"Degraded" no longer shows** for services the world does not need (weather, search, routing, the update check)
  (GitHub #23).
- **Reduced the chance of the server stopping writing files** if its session folder is deleted while it runs
  (GitHub #27, #54).

If you want to talk about this mod with me or other people, join my Discord server at
[discord.gg/tgf](https://discord.gg/tgf) and head to the #beamng-earth channel.

## 1.5.3 beta (2026-10-19)

Works with BeamNG.drive 0.40.

### High-speed driving
- **Reduced the chance of driving onto bridges and into buildings before they have collision at high speed.** Their
  collision is now made solid as soon as the car is a few seconds away instead of waiting for the next periodic
  rebuild. In testing at about 185 mph, collision was ready at least 480 m ahead of the car (before: as little as
  32 m).
- **Road surfaces should keep up better at high speed.** Above about 55 mph the world server builds the road tiles
  along your path, up to 14 seconds of driving ahead, in the order you will reach them. Things beside and behind you
  come later.
- **The ground under the car now comes first.** The terrain is built ahead of road tiles and far-away scenery when the
  server is busy.
- **Reduced the chance of falling off the edge of the loaded ground.** If the ground ahead is ever late (a slow first
  visit, a busy computer), the game now pauses at the edge with "Waiting for collision to load here" instead of letting
  the car drive off, and carries on by itself once it has loaded.

### Teleporting (drop the car at the camera)
- **Reduced the chance of falling through bridges and buildings after a teleport.** The pause now also waits for the
  bridges, tunnels, sidewalks and buildings around the car to have collision, then sets the car down on them.
- **Teleports to places that are already partly loaded pause too** if their bridges and buildings are not ready yet.
- **Dropping the car under a bridge** now lands it on the road below instead of on the bridge deck.

### Traffic and streets (thanks to hashk014, PR #35)
- **Roundabouts:** traffic now drives one way round in the right direction (the mapped one, else your country's
  driving side), cars on the roundabout have priority, and entries get give-way signs.
- **Traffic slows down for tight bends and hairpins**, braking in time, and follows speed limits that change partway
  along a road. Straight roads keep their posted limit.
- **Narrow old-town streets** between close buildings are drawn as narrow as 3 m wide with narrower sidewalks,
  instead of a wider default that ran into the buildings. Traffic takes narrow two-way streets more slowly.

### BeamNG.drive 0.40
- **Shingle roofs and runway markings should show their textures again.** 0.40 moved some of the game textures
  BeamNG.Earth uses.

### Installing from source (thanks to hashk014, PR #34)
- **Clearer help on Windows when a Python package cannot be installed.** With a Python too new for DuckDB's
  ready-made package, the installer now stops at once and explains how to use 64-bit Python 3.12 or the standalone
  .exe instead of failing after a long build and suggesting a network problem. Only affects installing from the source
  code; the .exe is unchanged.

### Other fixes
- **Grass should come back after starting the BeamNG.Earth map again in the same game session** (for example after
  going back to the main menu).

### Known issues
- Bridges are not perfect yet, and long sessions get more stuttery until you restart the game.
- A very fast drive through a dense city on a first visit can still outrun the road surfaces.

## 1.5.2 beta (2026-10-19)

Works with BeamNG.drive 0.40. Tested on 0.40.0: loading the world, driving in Baltimore, the Golden Gate, and terrain
blocks loading while you drive.

### BeamNG.drive 0.40
- **The map, welcome and feedback screens now open the way 0.40 expects.** 0.40 changed how mods switch UI
  screens; BeamNG.Earth uses the new way and falls back to the old one.
- **Parked cars follow 0.40's renamed parked-traffic setting.** 0.40 renamed the option that sets how many parked
  cars there are; BeamNG.Earth reads the new name first.
- **The Linux grass patch (gcpatch) now works on 0.40.** It finds its place in the new game version on its own, so
  grass should stay when terrain blocks move.

### Tips after updating the game to 0.40
- **0.40 turns all mods off after the update.** Turn mods back on from the main menu, then check that BeamNG.Earth
  is on under Mods > Manage.
- **0.40 may reset your units.** If the speedometer shows km/h, switch it back to mph in the game's options.

### Known issues
- Same as 1.5.0: bridges are not perfect yet, high-speed driving still stutters while the world loads, and long
  sessions get more stuttery until you restart the game.
- 0.40's new weather has not been tested together with BeamNG.Earth's real weather yet.

## 1.5.1 beta (2026-10-19)

Works with BeamNG.drive 0.39.4.

### Buildings
- **Reduced the chance for buildings to spawn floating.** Buildings far from where the map was last centred were
  placed without the curve of the Earth, so they could float by several metres (about 5 m at 8 km, up to 18 m at
  15 km). They now use the same ground height as the terrain.
- **Reduced the chance of gaps under distant buildings.** Their walls now reach a few metres below the ground,
  which hides gaps where the distant terrain is less detailed.

### Update notice
- **The "new version available" notice now stays on screen** in the top-left corner until you choose **Open
  releases page** or **Dismiss**. Dismiss hides it until the next version comes out.
- **Open releases page should now open your browser on Linux too.** The world server opens it, because the game's
  own browser call does nothing in the native Linux version.

### Game updates
- **The launcher now tells you when a game update has turned your mods off**, and how to turn BeamNG.Earth back
  on.
- **The Linux grass patch (gcpatch) is more likely to keep working after a game update.** It can now find its place
  in a new game version on its own.

### Known issues
- Same as 1.5.0: bridges are not perfect yet, high-speed driving still stutters while the world loads, and long
  sessions get more stuttery until you restart the game.

## 1.5.0 (2026-10-18)

The first release out of beta. Big themes: real bridges and tunnels, smoother driving, and credits for every data
source.

### Bridges
- **Real bridge types.** Truss, arch, suspension, cable-stayed and movable bridges are built with their real
  structure, from the US National Bridge Inventory (FHWA) and Wikidata (worldwide). Examples: the Queensboro, the
  Golden Gate, Sydney Harbour, the Rainbow Bridge, Tsing Ma, Tower Bridge.
- **Real heights and shapes.** Deck heights use the inventory's clearance over shipping channels. Decks no longer
  sag between supports. Anchor piers stand at the ends. Twin carriageways of one bridge sit at the same height.
  Double-deck bridges keep the right gap between decks.
- **Painted bridges** in their mapped colour (Golden Gate red, for example). Mapped towers and walkways are drawn as
  part of the bridge, not as buildings with windows.
- **Clearer roads on bridges.** Roads pass through bridge towers and gate buildings. Machine-detected "buildings" on
  bridges and on water (often barges or decks) are removed.
- Ramps start flush with their intersections.

### Tunnels
- **Mapped tunnels follow what's over them.** Depending on that, a tunnel becomes open road, a low stone arch or a
  full tube.
- **Inside.** Lamps on the walls and a darker inner wall.
- **At the mouths.** The portal faces reach the ground. Buildings over tunnels sit above the road. Dark gaps at
  arch mouths are fixed.
- Central Park's sunken roads and park bridges.
- Faster loading near long tunnels (for example the Gotthard).

### Streets and cities
- Street trees along sidewalks, medians on divided roads, and paved plazas and squares.
- Parking garages you can drive into, with ramps.
- Stoops and front steps start from the ground at the door.
- Buildings use their mapped wall material (stone, brick, glass).
- One broken white centre line outside the Americas.
- Props were mirrored (doors backwards on some walls); fixed.
- Rocks and plants sit on the graded ground beside roads.
- Italian orthophotos. Bare scree instead of false snow on mountain passes.

### Performance
- **Smaller hitch each time the terrain moves under you.** Each terrain block now loads only the ground materials it
  uses. In tests the stall dropped from about 300–440 ms to under 100 ms.
- **Buildings have a level of detail.** About a third of a mile away they switch to a simpler version: no window
  bays, roof clutter or steps.
- **What you're looking at loads first.** Road, tree and building tiles in front of the camera are built before
  the ones behind you.
- **Faster world building.** Road tiles build faster, and more of the server's terrain work runs in Rust.
- **Disk space fix.** The game's terrain texture cache no longer grows by about 550 MB a day; a session's entries
  are removed with it. Old entries from earlier versions stay in `temp/art/terrainmaterialcache` until you delete
  them.

### Gameplay
- **Dropping the car far away with the free camera is safe now.** The game pauses, with a banner saying it's waiting
  for collision to load, until the ground under the car has loaded. Then it resumes, instead of the car falling
  through the world.
- **At the edge of the loaded ground the game pauses instead of braking the car.** This happens when the server can't
  move the terrain (for example if it has stopped). It resumes once the ground follows; you can also resume yourself
  and drive back.
- **Credits show every data source** used around you: imagery, elevation, map data (OpenStreetMap, Overture,
  Microsoft, TomTom, and others), land cover, trees, sea depth, bridges, airports, gravity and weather. Each has a
  short name; the full wording stays on the settings page.
- The connection banner says whether the world server or a data provider is the problem.
- The launcher window is easier to read.
- The Windows .exe triggers fewer antivirus false positives.

### Known issues
- Bridges are much better but not perfect yet.
- Houses and buildings float above the ground in many parts of the world.
- High-speed driving still stutters while the world loads around you.
- A long session (about an hour of driving and teleporting) gets steadily more stuttery. Restarting the game
  clears it. The cause is being investigated (GPU memory fragmentation is the main suspect).
