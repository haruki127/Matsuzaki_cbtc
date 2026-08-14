//
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU Lesser General Public License as published by
// the Free Software Foundation, either version 3 of the License, or
// (at your option) any later version.
// 
// This program is distributed in the hope that it will be useful,
// but WITHOUT ANY WARRANTY; without even the implied warranty of
// MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
// GNU Lesser General Public License for more details.
// 
// You should have received a copy of the GNU Lesser General Public License
// along with this program.  If not, see http://www.gnu.org/licenses/.
// 

package org.car2x.veins.modules.application.cbtcSim.sim1Modules;

import org.car2x.veins.modules.application.cbtcSim.base80211p.CBTCBaseApplLayer;

simple Train11p extends CBTCBaseApplLayer
{
    parameters:
        @class(veins::Train11p);
        @display("i=block/app2");

        //Fail-safe reaction to a loss of the wayside link (TS-JAM-JP-02).
        //When the last valid WOM becomes older than womTimeout the train can no longer
        //trust its stop pattern, so it applies emergency braking. 0s disables the check,
        //which reproduces the legacy behaviour of holding the last WOM indefinitely.
        double womTimeout = default(0s) @unit(s);

        //Cruising speed. Must stay below the vehicle's maxSpeed in the SUMO route file:
        //the train only leaves the accelerating phase once it reaches cruiseSpeed - 1,
        //so a value at or above maxSpeed means it never cruises and never stops at a station.
        double cruiseSpeed = default(20);

        //Maps a position along the whole line to the SUMO edge carrying it, per train.
        //Needed where the line is split into several edges (e.g. a passing loop), because
        //the legacy stop logic assumes one edge whose offset is given by departurePoint.
        //  format: <vehicleId>=<edge>:<xStart>:<xEnd>,... ; <vehicleId>=...
        //  xEnd < xStart marks an edge running in the -x direction.
        //Empty keeps the legacy single-edge behaviour.
        string routeSegments = default("");

        //Offset between a position along the line and the position along the single edge,
        //used only when routeSegments is empty.
        double departurePoint = default(2500);
}

