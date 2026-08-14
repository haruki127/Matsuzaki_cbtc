//
// TS-JAM-JP-01 network definition (based on CBTCSim1.ned).
//
// NOTE ON TOPOLOGY:
//   The research plan calls for a 2-station A--B single line. The station list,
//   departure point and LMA logic are HARD-CODED in
//   src/.../cbtcSim/sim1Modules/sim1Parameters.h (stationsLocs has 9 entries).
//   To keep this scenario runnable WITHOUT a C++ rebuild of the movement model,
//   the module counts stay at 9 to match that header; A-station and B-station are
//   chosen LOGICALLY in omnetpp.ini: station[7]/wsu[7] = A (20000 m),
//   station[8]/wsu[8] = B (22500 m, the communication-mandatory zone that the
//   jammer targets).
//
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU Lesser General Public License as published by
// the Free Software Foundation, either version 3 of the License, or
// (at your option) any later version.
//

import org.car2x.veins.base.connectionManager.ConnectionManager;
import org.car2x.veins.base.modules.BaseWorldUtility;
import org.car2x.veins.modules.mobility.traci.TraCIScenarioManager*;
import org.car2x.veins.modules.world.annotations.AnnotationManager;
import org.car2x.veins.visualizer.roads.RoadsCanvasVisualizer;
import org.car2x.veins.modules.application.cbtcSim.nodes.Train;
import org.car2x.veins.modules.application.cbtcSim.nodes.WSU;
import org.car2x.veins.modules.application.cbtcSim.nodes.Station;


network TSJamJP01
{
    parameters:
        double playgroundSizeX @unit(m);
        double playgroundSizeY @unit(m);
        double playgroundSizeZ @unit(m);
        @display("bgb=$playgroundSizeX,$playgroundSizeY");
    submodules:

        annotations: AnnotationManager {
            @display("p=250,2500");
        }

        connectionManager: ConnectionManager {
            parameters:
                @display("p=150,2500;i=abstract/multicast");
        }

        world: BaseWorldUtility {
            parameters:
                playgroundSizeX = playgroundSizeX;
                playgroundSizeY = playgroundSizeY;
                playgroundSizeZ = playgroundSizeZ;
                @display("p=50,2500;i=misc/globe");
        }

        manager: TraCIScenarioManagerLaunchd {
            parameters:
                @display("p=500,2500");
        }

        roadsCanvasVisualizer: RoadsCanvasVisualizer {
            @display("p=300,2500");
        }

        node[0]: Train {
            @display("i=veins/node/train;is=s");
        }

        station[9]: Station {
            @display("p=250,50;i=veins/trainstation");
        }

        wsu[9]: WSU {
            @display("p=50,50;i=device/antennatower;is=s");
        }


    connections allowunconnected:

}
