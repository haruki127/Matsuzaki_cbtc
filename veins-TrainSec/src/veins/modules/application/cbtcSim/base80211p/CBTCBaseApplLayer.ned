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

package org.car2x.veins.modules.application.cbtcSim.base80211p;
import org.car2x.veins.base.modules.IBaseApplLayer;

//
// CBTC application layer base class.
//
// @author David Eckhoff
//
// @see CBTCBaseApplLayer
// @see Nic80211p
// @see Mac1609_4
// @see PhyLayer80211p
//
simple CBTCBaseApplLayer like IBaseApplLayer
{
    parameters:
        @class(veins::CBTCBaseApplLayer);
        int headerLength = default(88bit) @unit(bit); //header length of the application
        
        //the beacon paramters here will be unified for TSMs and WOMs
        //i.e., the beacon can be a TSM if the module is a Train or WOM if the module is WSU
        //customizing values for Trains and WSUs can be done separately
        //the related parameters are: sendBeacons, beaconLengthBits, beaconUserPriority, beaconInterval
        //================================================================================
        bool sendBeacons = default(true); //tells the applayer to periodically send beacons
        int beaconLengthBits = default(256bit) @unit(bit); //the length of a beacon packet
        int beaconUserPriority = default(7); //the user priority (UP) of the beacon messages
        double beaconInterval = default(1s) @unit(s); //the intervall between 2 beacon messages

        int dataLengthBits = default(1024bit) @unit(bit); //the length of a data packet
        bool dataOnSch = default(false); //tells the applayer whether to use a service channel for datapackets or the control channel
        int dataUserPriority = default(7); //the default user priority (UP) for data packets

        bool avoidBeaconSynchronization = default(true); //don't start beaconing directly after node was created but delay to avoid artifical synchronization

        bool sendWSA = default(false);
        int wsaLengthBits = default(250bit) @unit(bit);
        double wsaInterval =  default(1s) @unit(s);
        
        string moduleType; //types are: "WSU" and "Train"
        
        //attacks' parameters
        string attackType;
        double attackProbability = default(0);
        double lowerTSMDelay = default(0);
        double upperTSMDelay = default(0);
        double lowerWOMDelay = default(0);
        double upperWOMDelay = default(0);
        double lowerPositionOffset = default(0);
        double upperPositionOffset = default(0);
        double lowerSpeedOffset = default(0);
        double upperSpeedOffset = default(0);
        double lowerLMAOffset = default(0);
        double upperLMAOffset = default(0);
        double speedChangeMinPercentage = default(0);
        double speedChangeMaxPercentage = default(0);

        //Track layout. Empty keeps the station list hard-coded in sim1Parameters.h
        //(9 stations at 2500..22500 m), which is what cbtc-sim1 and ts-jam-jp-01 expect.
        //Scenarios on a different line override it, e.g. "0,2500,5000".
        string stationLocations = default("");

        //Cruising speed. Both the train and the wayside must be told the same value:
        //the train drives to it, and the wayside judges over/under-speed against it.
        //Keep it below the vehicle's maxSpeed in the SUMO route file, otherwise the
        //train never reaches the cruising phase and never stops at a station.
        double cruiseSpeed = default(20);

        //jamming attack (Phase A: app-layer effect model) parameters
        //Activated by setting attackType = "JAMMING" on the node whose
        //transmissions represent the jammed link (typically the B-station WSU).
        //During the active jamming window that node's outgoing messages
        //(e.g. the WOM carrying stop-position/LMA info) are not delivered,
        //modelling "stop-position info cannot be received" (research plan 10.2).
        string jammingPattern = default("NONE");           //NONE | CONTINUOUS(J1) | PERIODIC(J2) | RANDOM(J3) | TRACE(J4)
        double jammingStartTime = default(0s) @unit(s);    //start of the jamming window
        double jammingEndTime = default(-1s) @unit(s);     //end of the jamming window; <0 = until end of simulation
        double jammingOnDuration = default(1s) @unit(s);   //PERIODIC: length of the ON (jamming) phase
        double jammingOffDuration = default(1s) @unit(s);  //PERIODIC: length of the OFF (quiet) phase
        double jammingDropProbability = default(1.0);      //intensity: prob. a message is lost while jamming is active (weak<mid<strong)
        //RANDOM(J3) only: the ON/OFF decision is drawn once per slot and held for the whole slot,
        //so the interference forms bursts instead of an independent coin flip per message.
        //Set jammingSlotDuration = 0s to restore the legacy per-message behaviour.
        double jammingSlotDuration = default(5s) @unit(s); //RANDOM: slot length; 0s = legacy per-message randomness
        double jammingSlotOnProbability = default(0.5);    //RANDOM: probability that a given slot is jamming (ON)
        //TRACE(J4) only: replay a real-device measured outage trace. CSV rows "start_s,end_s,drop_prob"
        //give jammed intervals (seconds relative to jammingStartTime) each with its own drop probability.
        //Lets the simulated train react to the interference actually measured on the SDR rig.
        string jammingTraceFile = default("");             //TRACE: path to the trace CSV



    gates:
        input lowerLayerIn; // from mac layer
        output lowerLayerOut; // to mac layer
        input lowerControlIn;
        output lowerControlOut;
}