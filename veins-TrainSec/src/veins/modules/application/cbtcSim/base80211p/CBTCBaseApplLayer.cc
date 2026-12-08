//
// Copyright (C) 2011 David Eckhoff <eckhoff@cs.fau.de>
//
// Documentation for these modules is at http://veins.car2x.org/
//
// SPDX-License-Identifier: GPL-2.0-or-later
//
// This program is free software; you can redistribute it and/or modify
// it under the terms of the GNU General Public License as published by
// the Free Software Foundation; either version 2 of the License, or
// (at your option) any later version.
//
// This program is distributed in the hope that it will be useful,
// but WITHOUT ANY WARRANTY; without even the implied warranty of
// MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
// GNU General Public License for more details.
//
// You should have received a copy of the GNU General Public License
// along with this program; if not, write to the Free Software
// Foundation, Inc., 59 Temple Place, Suite 330, Boston, MA  02111-1307  USA
//

#include "veins/modules/application/cbtcSim/base80211p/CBTCBaseApplLayer.h"

#include <cmath>
#include <fstream>
#include <sstream>

using namespace veins;

void CBTCBaseApplLayer::initialize(int stage)
{
    BaseApplLayer::initialize(stage);

    if (stage == 0) {

        // initialize pointers to other modules
        if (FindModule<TraCIMobility*>::findSubModule(getParentModule())) {
            mobility = TraCIMobilityAccess().get(getParentModule());
            traci = mobility->getCommandInterface();
            traciVehicle = mobility->getVehicleCommandInterface();
        }
        else {
            traci = nullptr;
            mobility = nullptr;
            traciVehicle = nullptr;
        }

        annotations = AnnotationManagerAccess().getIfExists();
        ASSERT(annotations);

        mac = FindModule<DemoBaseApplLayerToMac1609_4Interface*>::findSubModule(getParentModule());
        ASSERT(mac);

        // read parameters
        headerLength = par("headerLength");
        sendBeacons = par("sendBeacons").boolValue();
        beaconLengthBits = par("beaconLengthBits");
        beaconUserPriority = par("beaconUserPriority");
        beaconInterval = par("beaconInterval");

        dataLengthBits = par("dataLengthBits");
        dataOnSch = par("dataOnSch").boolValue();
        dataUserPriority = par("dataUserPriority");

        wsaInterval = par("wsaInterval").doubleValue();
        currentOfferedServiceId = -1;

        moduleType = par("moduleType").stdstringValue(); //determines if a module is a train or a WSU

        //attacks' parameters
        attackType = par("attackType").stdstringValue();
        attackProbability = par("attackProbability");
        lowerTSMDelay = par("lowerTSMDelay");
        upperTSMDelay = par("upperTSMDelay");
        lowerWOMDelay = par("lowerWOMDelay");
        upperWOMDelay = par("upperWOMDelay");
        lowerPositionOffset = par("lowerPositionOffset");
        upperPositionOffset = par("upperPositionOffset");
        lowerSpeedOffset = par("lowerSpeedOffset");
        upperSpeedOffset = par("upperSpeedOffset");
        lowerLMAOffset = par("lowerLMAOffset");
        upperLMAOffset = par("upperLMAOffset");
        speedChangeMinPercentage = par("speedChangeMinPercentage");
        speedChangeMaxPercentage = par("speedChangeMaxPercentage");

        //jamming attack (Phase A) parameters
        jammingPattern = par("jammingPattern").stdstringValue();
        jammingStartTime = par("jammingStartTime");
        jammingEndTime = par("jammingEndTime");
        jammingOnDuration = par("jammingOnDuration");
        jammingOffDuration = par("jammingOffDuration");
        jammingDropProbability = par("jammingDropProbability");
        jammingSlotDuration = par("jammingSlotDuration");
        jammingSlotOnProbability = par("jammingSlotOnProbability");
        jammingCurrentSlot = -1;
        jammingCurrentSlotActive = false;
        jammedMessages = 0;
        jammingTraceFile = par("jammingTraceFile").stdstringValue();
        if (jammingPattern.compare("TRACE") == 0) {
            loadJammingTrace(jammingTraceFile);
        }



        isParked = false;

        findHost()->subscribe(BaseMobility::mobilityStateChangedSignal, this);
        findHost()->subscribe(TraCIMobility::parkingStateChangedSignal, this);

        sendTSMEvt = new cMessage("tsm evt", SEND_TSM_EVT);
        sendWOMEvt = new cMessage("wom evt", SEND_WOM_EVT);
        sendWSAEvt = new cMessage("wsa evt", SEND_WSA_EVT);


        generatedTSMs = 0;
        generatedWOMs = 0;
        generatedWSAs = 0;
        generatedWSMs = 0;
        receivedTSMs = 0;
        receivedWOMs = 0;
        receivedWSAs = 0;
        receivedWSMs = 0;

        generatedEBCs = 0;

    }
    else if (stage == 1) {

        // store MAC address for quick access
        myId = mac->getMACAddress();

        // simulate asynchronous channel access

        if (dataOnSch == true && !mac->isChannelSwitchingActive()) {
            dataOnSch = false;
            EV_ERROR << "App wants to send data on SCH but MAC doesn't use any SCH. Sending all data on CCH" << std::endl;
        }
        simtime_t firstBeacon = simTime();

        if (par("avoidBeaconSynchronization").boolValue() == true) {

            simtime_t randomOffset = dblrand() * beaconInterval;
            firstBeacon = simTime() + randomOffset;

            if (mac->isChannelSwitchingActive() == true) {
                if (beaconInterval.raw() % (mac->getSwitchingInterval().raw() * 2)) {
                    EV_ERROR << "The beacon interval (" << beaconInterval << ") is smaller than or not a multiple of  one synchronization interval (" << 2 * mac->getSwitchingInterval() << "). This means that beacons are generated during SCH intervals" << std::endl;
                }
                firstBeacon = computeAsynchronousSendingTime(beaconInterval, ChannelType::control);
            }

            if (sendBeacons) {

                if (moduleType.compare(train_s) == 0) {
                    scheduleAt(firstBeacon, sendTSMEvt);
                }


                else if(moduleType.compare(wsu_s) == 0) {
                    scheduleAt(firstBeacon, sendWOMEvt);
                }
            }


        }
    }
}

simtime_t CBTCBaseApplLayer::computeAsynchronousSendingTime(simtime_t interval, ChannelType chan)
{

    /*
     * avoid that periodic messages for one channel type are scheduled in the other channel interval
     * when alternate access is enabled in the MAC
     */

    simtime_t randomOffset = dblrand() * interval;
    simtime_t firstEvent;
    simtime_t switchingInterval = mac->getSwitchingInterval(); // usually 0.050s
    simtime_t nextCCH;

    /*
     * start event earliest in next CCH (or SCH) interval. For alignment, first find the next CCH interval
     * To find out next CCH, go back to start of current interval and add two or one intervals
     * depending on type of current interval
     */

    if (mac->isCurrentChannelCCH()) {
        nextCCH = simTime() - SimTime().setRaw(simTime().raw() % switchingInterval.raw()) + switchingInterval * 2;
    }
    else {
        nextCCH = simTime() - SimTime().setRaw(simTime().raw() % switchingInterval.raw()) + switchingInterval;
    }

    firstEvent = nextCCH + randomOffset;

    // check if firstEvent lies within the correct interval and, if not, move to previous interval

    if (firstEvent.raw() % (2 * switchingInterval.raw()) > switchingInterval.raw()) {
        // firstEvent is within a sch interval
        if (chan == ChannelType::control) firstEvent -= switchingInterval;
    }
    else {
        // firstEvent is within a cch interval, so adjust for SCH messages
        if (chan == ChannelType::service) firstEvent += switchingInterval;
    }

    return firstEvent;
}

void CBTCBaseApplLayer::populateWSM(BaseFrame1609_4* wsm, LAddress::L2Type rcvId, int serial)
{
    wsm->setRecipientAddress(rcvId);
    wsm->setBitLength(headerLength);

    if (TrainStatusMessage* tsm = dynamic_cast<TrainStatusMessage*>(wsm)) {
        tsm->setPsid(-1);
        tsm->setChannelNumber(static_cast<int>(Channel::cch));
        tsm->addBitLength(beaconLengthBits);
        tsm->setUserPriority(beaconUserPriority);
    }


    else if (WaysideOperationalMessage* wom = dynamic_cast<WaysideOperationalMessage*>(wsm)) {
        wom->setSenderWSUPosition(curPosition);
        wom->setPsid(-1);
        wom->setChannelNumber(static_cast<int>(Channel::cch));
        wom->addBitLength(beaconLengthBits);
        wom->setUserPriority(beaconUserPriority);
    }

    else if (DemoServiceAdvertisment* wsa = dynamic_cast<DemoServiceAdvertisment*>(wsm)) {
        wsa->setChannelNumber(static_cast<int>(Channel::cch));
        wsa->setTargetChannel(static_cast<int>(currentServiceChannel));
        wsa->setPsid(currentOfferedServiceId);
        wsa->setServiceDescription(currentServiceDescription.c_str());
    }
    else {
        if (dataOnSch)
            wsm->setChannelNumber(static_cast<int>(Channel::sch1)); // will be rewritten at Mac1609_4 to actual Service Channel. This is just so no controlInfo is needed
        else
            wsm->setChannelNumber(static_cast<int>(Channel::cch));
        wsm->addBitLength(dataLengthBits);
        wsm->setUserPriority(dataUserPriority);
    }
}

void CBTCBaseApplLayer::receiveSignal(cComponent* source, simsignal_t signalID, cObject* obj, cObject* details)
{
    Enter_Method_Silent();
    if (signalID == BaseMobility::mobilityStateChangedSignal) {
        handlePositionUpdate(obj);
    }
    else if (signalID == TraCIMobility::parkingStateChangedSignal) {
        handleParkingUpdate(obj);
    }
}

void CBTCBaseApplLayer::handlePositionUpdate(cObject* obj)
{
    ChannelMobilityPtrType const mobility = check_and_cast<ChannelMobilityPtrType>(obj);
    curPosition = mobility->getPositionAt(simTime());
    curSpeed = mobility->getCurrentSpeed();
}

void CBTCBaseApplLayer::handleParkingUpdate(cObject* obj)
{
    isParked = mobility->getParkingState();
}


double CBTCBaseApplLayer::randomNumber(){
    return static_cast<double>(std::rand()) / RAND_MAX;
}

//Track layout is given as text so that a scenario can describe a line that differs
//from the one hard-coded in sim1Parameters.h, e.g. stationLocations = "0,2500,5000".
std::vector<double> CBTCBaseApplLayer::parseDoubleList(const std::string& spec)
{
    std::vector<double> values;
    std::stringstream stream(spec);
    std::string item;
    while (std::getline(stream, item, ',')) {
        size_t begin = item.find_first_not_of(" \t");
        if (begin == std::string::npos) continue;
        size_t end = item.find_last_not_of(" \t");
        values.push_back(std::stod(item.substr(begin, end - begin + 1)));
    }
    return values;
}

bool CBTCBaseApplLayer::isJammed(simtime_t t)
{
    // Only nodes explicitly marked as jammers participate.
    if (attackType.compare("JAMMING") != 0) return false;
    if (jammingPattern.compare("NONE") == 0) return false;

    // Outside the jamming window?
    if (t < jammingStartTime) return false;
    if (jammingEndTime >= SIMTIME_ZERO && t > jammingEndTime) return false;

    // TRACE (J4): replay a real measured outage trace. Drop with the per-interval
    // probability if t falls in a jammed interval; otherwise the link is clear.
    if (jammingPattern.compare("TRACE") == 0) {
        double rel = (t - jammingStartTime).dbl();
        for (size_t k = 0; k < jammingTrace.size(); ++k) {
            if (rel >= jammingTrace[k].start && rel < jammingTrace[k].end) {
                return dblrand() < jammingTrace[k].dropProb;
            }
        }
        return false; // outside every jammed interval -> not jammed
    }

    bool active;
    if (jammingPattern.compare("CONTINUOUS") == 0) {          // J1
        active = true;
    }
    else if (jammingPattern.compare("PERIODIC") == 0) {       // J2
        double period = (jammingOnDuration + jammingOffDuration).dbl();
        if (period <= 0) {
            active = true;
        }
        else {
            double phase = std::fmod((t - jammingStartTime).dbl(), period);
            active = (phase < jammingOnDuration.dbl());
        }
    }
    else if (jammingPattern.compare("RANDOM") == 0) {         // J3
        // Draw the ON/OFF decision once per slot and hold it, so the interference forms
        // bursts. Without this the RANDOM pattern degenerates into CONTINUOUS, because
        // both would fall through to the same per-message drop probability below.
        double slotLength = jammingSlotDuration.dbl();
        if (slotLength <= 0) {
            active = true; // legacy behaviour: per-message randomness only
        }
        else {
            long slot = static_cast<long>(std::floor((t - jammingStartTime).dbl() / slotLength));
            if (slot != jammingCurrentSlot) {
                jammingCurrentSlot = slot;
                jammingCurrentSlotActive = (dblrand() < jammingSlotOnProbability);
            }
            active = jammingCurrentSlotActive;
        }
    }
    else {
        return false; // unknown pattern -> no jamming
    }

    if (!active) return false;

    // Intensity (weak<mid<strong): probability a message is lost while jamming is active.
    // dblrand() uses OMNeT++'s RNG so results are reproducible via seed-set (research plan 15.2).
    return dblrand() < jammingDropProbability;
}

// Load a real-device outage trace (TRACE / J4). CSV rows: start_s,end_s,drop_prob
// (seconds relative to jammingStartTime). Lines starting with '#' and a header line
// whose first field is non-numeric are skipped. Produced by make_trace.py from the
// attacker jammer events.csv aligned to simulation time.
void CBTCBaseApplLayer::loadJammingTrace(const std::string& path)
{
    jammingTrace.clear();
    if (path.empty()) {
        throw cRuntimeError("jammingPattern=TRACE but jammingTraceFile is empty");
    }
    std::ifstream in(path.c_str());
    if (!in.is_open()) {
        throw cRuntimeError("cannot open jammingTraceFile '%s'", path.c_str());
    }
    std::string line;
    while (std::getline(in, line)) {
        if (line.empty() || line[0] == '#') continue;
        for (size_t i = 0; i < line.size(); ++i) {
            if (line[i] == ',') line[i] = ' ';
        }
        std::istringstream ss(line);
        double s, e, p;
        if (!(ss >> s >> e >> p)) continue; // header or malformed row -> skip
        if (e > s) {
            JamInterval iv; iv.start = s; iv.end = e; iv.dropProb = p;
            jammingTrace.push_back(iv);
        }
    }
    EV << "CBTC jamming TRACE loaded: " << jammingTrace.size()
       << " intervals from " << path << "\n";
    if (jammingTrace.empty()) {
        throw cRuntimeError("jammingTraceFile '%s' had no usable intervals", path.c_str());
    }
}

void CBTCBaseApplLayer::handleLowerMsg(cMessage* msg)
{

    BaseFrame1609_4* wsm = dynamic_cast<BaseFrame1609_4*>(msg);
    ASSERT(wsm);

    if (TrainStatusMessage* tsm = dynamic_cast<TrainStatusMessage*>(wsm)) {
        receivedTSMs++;
        onTSM(tsm);
    }

    else if (WaysideOperationalMessage* wom = dynamic_cast<WaysideOperationalMessage*>(wsm)) {
        receivedWOMs++;
        onWOM(wom);
    }

    else if (DemoServiceAdvertisment* wsa = dynamic_cast<DemoServiceAdvertisment*>(wsm)) {
        receivedWSAs++;
        onWSA(wsa);
    }

    else {
        receivedWSMs++;
        onWSM(wsm);
    }

    delete (msg);
}

void CBTCBaseApplLayer::handleSelfMsg(cMessage* msg)
{
    switch (msg->getKind()) {

    case SEND_WSA_EVT: {
        DemoServiceAdvertisment* wsa = new DemoServiceAdvertisment();
        populateWSM(wsa);
        sendDown(wsa);
        scheduleAt(simTime() + wsaInterval, sendWSAEvt);
        break;
    }

    default: {
        if (msg) EV_WARN << "APP: Error: Got Self Message of unknown kind! Name: " << msg->getName() << endl;
        break;
    }

    }

}

void CBTCBaseApplLayer::finish()
{
    recordScalar("generatedWSMs", generatedWSMs);
    recordScalar("receivedWSMs", receivedWSMs);

    recordScalar("generatedTSMs", generatedTSMs);
    recordScalar("receivedTSMs", receivedTSMs);

    recordScalar("generatedWOMs", generatedWOMs);
    recordScalar("receivedWOMs", receivedWOMs);

    recordScalar("generatedWSAs", generatedWSAs);
    recordScalar("receivedWSAs", receivedWSAs);

    recordScalar("generatedEBCs", generatedEBCs);

    recordScalar("jammedMessages", jammedMessages);

}

CBTCBaseApplLayer::~CBTCBaseApplLayer()
{
    cancelAndDelete(sendTSMEvt);
    cancelAndDelete(sendWOMEvt);
    cancelAndDelete(sendWSAEvt);

    findHost()->unsubscribe(BaseMobility::mobilityStateChangedSignal, this);
}

void CBTCBaseApplLayer::startService(Channel channel, int serviceId, std::string serviceDescription)
{
    if (sendWSAEvt->isScheduled()) {
        throw cRuntimeError("Starting service although another service was already started");
    }

    mac->changeServiceChannel(channel);
    currentOfferedServiceId = serviceId;
    currentServiceChannel = channel;
    currentServiceDescription = serviceDescription;

    simtime_t wsaTime = computeAsynchronousSendingTime(wsaInterval, ChannelType::control);
    scheduleAt(wsaTime, sendWSAEvt);
}

void CBTCBaseApplLayer::stopService()
{
    cancelEvent(sendWSAEvt);
    currentOfferedServiceId = -1;
}

void CBTCBaseApplLayer::sendDown(cMessage* msg)
{
    checkAndTrackPacket(msg);
    if (isJammed(simTime())) {
        // Jamming: this transmission does not reach any receiver.
        jammedMessages++;
        EV_TRACE << "JAMMING: suppressing an outgoing message at t=" << simTime() << std::endl;
        delete msg;
        return;
    }
    BaseApplLayer::sendDown(msg);
}

void CBTCBaseApplLayer::sendDelayedDown(cMessage* msg, simtime_t delay)
{
    checkAndTrackPacket(msg);
    // The frame is actually transmitted at simTime()+delay, so evaluate jamming there.
    if (isJammed(simTime() + delay)) {
        jammedMessages++;
        EV_TRACE << "JAMMING: suppressing a delayed outgoing message at t=" << (simTime() + delay) << std::endl;
        delete msg;
        return;
    }
    BaseApplLayer::sendDelayedDown(msg, delay);
}

void CBTCBaseApplLayer::checkAndTrackPacket(cMessage* msg)
{
    if (dynamic_cast<TrainStatusMessage*>(msg)) {
        EV_TRACE << "sending down a TSM" << std::endl;
        generatedTSMs++;
    }

    else if (dynamic_cast<WaysideOperationalMessage*>(msg)) {
        EV_TRACE << "sending down a WOM" << std::endl;
        generatedWOMs++;
    }

    else if (dynamic_cast<DemoServiceAdvertisment*>(msg)) {
        EV_TRACE << "sending down a WSA" << std::endl;
        generatedWSAs++;
    }
    else if (dynamic_cast<BaseFrame1609_4*>(msg)) {
        EV_TRACE << "sending down a wsm" << std::endl;
        generatedWSMs++;
    }

}
