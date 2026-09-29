//
// TS-JAM-JP-02 network definition.
//
// TOPOLOGY:
//   西駅(0 m) -- 中央駅(2,500 m) -- 東駅(5,000 m) の単線 5 km。
//   駅部 (2,000〜3,000 m) だけ複線化されており、方向ごとに線路が分かれる。
//     東行き線 E_main_E / 西行き線 E_loop_W
//   それ以外の区間は1本の線路を両方向で共有する単線。
//
//   wsu[0]/station[0] = 西駅 (0 m)
//   wsu[1]/station[1] = 中央駅 (2,500 m)  <- 妨害対象
//   wsu[2]/station[2] = 東駅 (5,000 m)
//
//   TS-JAM-JP-01 とは異なり、駅の位置・巡航速度・経路対応表は
//   omnetpp.ini から設定する（sim1Parameters.h のハードコードに依存しない）。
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


network TSJamJP02
{
    parameters:
        double playgroundSizeX @unit(m);
        double playgroundSizeY @unit(m);
        double playgroundSizeZ @unit(m);
        @display("bgb=$playgroundSizeX,$playgroundSizeY");

    submodules:

        annotations: AnnotationManager {
            @display("p=250,900");
        }

        connectionManager: ConnectionManager {
            parameters:
                @display("p=150,900;i=abstract/multicast");
        }

        world: BaseWorldUtility {
            parameters:
                playgroundSizeX = playgroundSizeX;
                playgroundSizeY = playgroundSizeY;
                playgroundSizeZ = playgroundSizeZ;
                @display("p=50,900;i=misc/globe");
        }

        manager: TraCIScenarioManagerLaunchd {
            parameters:
                @display("p=500,900");
        }

        roadsCanvasVisualizer: RoadsCanvasVisualizer {
            @display("p=300,900");
        }

        node[0]: Train {
            @display("i=veins/node/train;is=s");
        }

        station[3]: Station {
            @display("p=250,50;i=veins/trainstation");
        }

        wsu[3]: WSU {
            @display("p=50,50;i=device/antennatower;is=s");
        }


    connections allowunconnected:

}
