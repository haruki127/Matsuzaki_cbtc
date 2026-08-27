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

simple WSU11p extends CBTCBaseApplLayer
{
    parameters:
        @class(veins::WSU11p);
        @display("i=block/app2");

        //Trains listed here run towards smaller x, so for them the station ahead is the
        //previous one in stationLocations and they approach this station from the +x side.
        //Empty means every train runs towards larger x, which is what the original
        //single-direction scenarios assume.
        //  e.g. reverseTrains = "train_west"
        string reverseTrains = default("");
}
