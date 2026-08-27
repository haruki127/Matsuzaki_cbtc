#include "veins/modules/application/cbtcSim/sim1Modules/Train11p.h"

#include <iostream>
#include <fstream>
#include <sstream>
#include <algorithm>

#include "veins/base/phyLayer/PhyToMacControlInfo.h"
#include "veins/modules/phy/DeciderResult80211.h"

using namespace veins;
using namespace std;

Define_Module(veins::Train11p);

//train's initialization
void Train11p::initialize(int stage)
{
    //initializing train
    CBTCBaseApplLayer::initialize(stage);

    if (stage == 0) {


        //create train ID
        trainID = mobility->getExternalId(); //setting the train ID (same ID in SUMO)

        //Track layout and speeds come from the scenario. The defaults reproduce the
        //values hard-coded in sim1Parameters.h, so existing scenarios are unaffected.
        //These must be read before Tcru/Sdec below, which are derived from them.
        params.Vcru = par("cruiseSpeed");
        params.Xdep = par("departurePoint");
        std::string stationSpec = par("stationLocations").stdstringValue();
        if (!stationSpec.empty()) {
            params.stationsLocs = parseDoubleList(stationSpec);
        }
        loadRouteSegments(par("routeSegments").stdstringValue());

        max_spd_stp_dist = pow(traci->vehicle(trainID).getMaxSpeed(), 2) / (2 * traci->vehicle(trainID).getDeccel());

        //computing Tcru: a train will speed up from zero to Vcru using its acceleration
        //equation used: difference_speed = acceleration * difference_time
        params.Tcru = params.Vcru / traci->vehicle(trainID).getAccel();

        //computing Sdec: assuming the train is operating at maximum speed and will slow down to zero using service braking
        //equation used: Vfinal^2 - Vinitial^2 = 2 * acceleration * displacement
        params.Sdec = pow(traci->vehicle(trainID).getMaxSpeed(), 2) / (2 * traci->vehicle(trainID).getDeccel());

        params.decel = traci->vehicle(trainID).getDeccel();
        params.emergency_decel = traci->vehicle(trainID).getEmergencyDecel();


        //start the first acceleration phase:
        op_phase = params.ACCELERATING_PHASE;
        traci->vehicle(trainID).slowDown(params.Vcru, params.Tcru);

        // --- Phase A evaluation metrics init (research plan ch.12) ---
        lastWOMRcvTime = 0;
        hasReceivedWOM = false;
        womTimeout = par("womTimeout");
        inWOMTimeout = false;
        womTimeoutEvents = 0;
        firstWOMTimeoutTime = -1;
        maxWOMStaleness = 0;
        lastWOMInterval = 0;
        womUpdateCount = 0;
        lmaUpdateCount = 0;
        dangerousLmaUpdates = 0;
        lastLMA = 0;
        womStalenessVec.setName("womStaleness");
        womIntervalVec.setName("womInterval");



        if(params.generateDatasets){
            //add the features' names if the dataset file didn't exist before
            std::string filename = "womFile.csv";
            std::ifstream file(filename);

            if(!file){
                ofstream womFile;
                womFile.open("womFile.csv",ios::app);
                assert(!womFile.fail());
                womFile << "tripID,rcvTime,sendTime,wsuID,wsuPosx,trainID,LMA,gtLMA,applyEB,adjustSpd,desiredSpd,rssi,attackType" << endl;
                womFile.close();
                assert(!womFile.fail());
            }

        }

    }

}


//train's behavior upon receiving a WaysideOperationalMessage (WOM) from a WSU
void Train11p::onWOM(WaysideOperationalMessage* wom)
{

    if(trainID.compare(wom->getReceiverTrainId()) == 0){

        double rssi = check_and_cast<DeciderResult80211*>(check_and_cast<PhyToMacControlInfo*>(wom->getControlInfo())->getDeciderResult())->getRecvPower_dBm();

        if(params.generateDatasets){
            ofstream womFile;
            womFile.open("womFile.csv",ios::app);
            assert(!womFile.fail());

            womFile << params.tripID << "," << simTime().dbl() << "," << wom->getSendTime().dbl() << "," << wom->getSenderWSUId() << "," <<
                    wom->getSenderWSUPosition().x << "," <<  trainID.c_str() << "," << wom->getLMA() << "," << wom->getGtLMA() << "," << wom->getApplyEmergencyBraking() << "," <<
                    wom->getAdjustSpeed() << "," << wom->getDesiredSpeed() << "," << rssi << "," << wom->getAttackType() << endl;

            womFile.close();
            assert(!womFile.fail());
        }


        // --- Phase A metrics: information freshness & stop-pattern updates ---
        simtime_t now = simTime();
        if (hasReceivedWOM) {
            double interval = (now - lastWOMRcvTime).dbl();
            lastWOMInterval = interval;
            womIntervalVec.record(interval); // 受信間隔 (research plan ch.12 通信)

            double newLMA = wom->getLMA();
            if (newLMA != lastLMA) {
                lmaUpdateCount++;                        // 停止パターン更新
                if (newLMA > lastLMA) dangerousLmaUpdates++; // 危険側更新（前方へ拡大）
            }
        }
        else {
            lmaUpdateCount++; // first WOM establishes the initial stop pattern
        }
        lastLMA = wom->getLMA();
        lastWOMRcvTime = now;
        hasReceivedWOM = true;
        inWOMTimeout = false; // 有効なWOMが届いたので通信途絶状態を解除
        womUpdateCount++; // 停止位置情報の受信成功回数

        setNewestWOM(*wom);
    }

}


void Train11p::handleSelfMsg(cMessage* msg)
{
    //populate and send a TSM
    switch (msg->getKind()) {

    case SEND_TSM_EVT: {

        //Sending TSMs periodically
        TrainStatusMessage* tsm = new TrainStatusMessage();
        tsm->setSendTime(simTime());
        tsm->setSenderTrainId(trainID.c_str());
        tsm->setAttackType("NORMAL");

        if(attackType.compare("RANDOM_POSITION_OFFSET") == 0 && randomNumber() < attackProbability) {
            Coord coord = mobility->getPositionAt(simTime());
            double randomOffset = randomNumber() * (upperPositionOffset - lowerPositionOffset) + lowerPositionOffset;
            coord.x += randomOffset;
            tsm->setTrainPosition(coord);
            tsm->setAttackType(attackType.c_str());
        }

        else {
            tsm->setTrainPosition(mobility->getPositionAt(simTime()));
        }


        //position ground truth
        tsm->setGtTrainPosition(mobility->getPositionAt(simTime()));

        if(attackType.compare("RANDOM_SPEED_OFFSET") == 0 && randomNumber() < attackProbability) {
            double randomOffset = randomNumber() * (upperSpeedOffset - lowerSpeedOffset) + lowerSpeedOffset;
            tsm->setTrainSpeed(mobility->getSpeed()+randomOffset);
            tsm->setAttackType(attackType.c_str());
        }

        else {
            tsm->setTrainSpeed(mobility->getSpeed());
        }


        //speed ground truth
        tsm->setGtTrainSpeed(mobility->getSpeed());

        tsm->setTrainAcceleration(traci->vehicle(trainID).getAcceleration());
        tsm->setTrainLength(traci->vehicle(trainID).getLength());
        tsm->setMaxSpdStpDist(max_spd_stp_dist);
        tsm->setOpPhase(op_phase.c_str());


        populateWSM(tsm);


        if(attackType.compare("RANDOM_TSM_DELAY") == 0 && randomNumber() < attackProbability) {
            double randomDelay = randomNumber() * (upperTSMDelay - lowerTSMDelay) + lowerTSMDelay;
            tsm->setAttackType(attackType.c_str());
            sendDelayedDown(tsm, randomDelay);
        }

        else{
            sendDown(tsm);
        }

        scheduleAt(simTime() + beaconInterval, sendTSMEvt);
        break;

    }

    default: {
        CBTCBaseApplLayer::handleSelfMsg(msg);
        break;
    }

    }

}


void Train11p::handlePositionUpdate(cObject* obj)
{

    // --- Phase A metric: information freshness (age of last valid control info) ---
    if (hasReceivedWOM) {
        double staleness = (simTime() - lastWOMRcvTime).dbl(); // 情報鮮度（最終正常受信からの経過）
        womStalenessVec.record(staleness);
        if (staleness > maxWOMStaleness) maxWOMStaleness = staleness;
        applyWOMTimeoutFailSafe(staleness);
    }

    //Train Movement Model

    if(newestWOM.getApplyEmergencyBraking()){
        //set the operational phase to emergency braking, only if it is not in emergency braking or stopping
        if(!(op_phase.compare(params.EMERGENCY_BRAKING_PHASE) == 0 || op_phase.compare(params.EMERGENCY_STOPPING_PHASE) == 0)){
            op_phase = params.EMERGENCY_BRAKING_PHASE;
        }

    }



    //condition to start ACCELERATING
    if(mobility->getSpeed() > 0 && (op_phase.compare(params.STOPPING_PHASE) == 0 || op_phase.compare(params.EMERGENCY_STOPPING_PHASE) == 0)){

        if(op_phase.compare(params.EMERGENCY_STOPPING_PHASE) == 0){
            traci->vehicle(trainID).setDeccel(params.decel); //set the deceleration back to service braking
        }

        op_phase = params.ACCELERATING_PHASE;
        traci->vehicle(trainID).slowDown(params.Vcru, params.Tcru);
    }

    //condition to start CRUISING
    if(mobility->getSpeed() >= params.Vcru - 1 && op_phase.compare(params.ACCELERATING_PHASE) == 0){
        op_phase = params.CRUISING_PHASE;
        traci->vehicle(trainID).setSpeed(params.Vcru);
    }


    //condition to start DECELERATING
    //Distances are measured along the direction of travel, so that a train running
    //in the -x direction sees a target ahead of it as a positive distance too.
    double LMA_decel_dist = direction * (newestWOM.getLMA() - mobility->getPositionAt(simTime()).x); //the stopping distance based on the current LMA
    if(LMA_decel_dist <= params.Sdec && op_phase.compare(params.CRUISING_PHASE) == 0){

        if(LMA_decel_dist > 0){

            double min_decel_dist = pow(mobility->getSpeed(), 2) / (2 * traci->vehicle(trainID).getDeccel()); //the minimum distance needed for the train to stop currently

            if(LMA_decel_dist < min_decel_dist) {
                //Service braking can no longer bring the train to a halt at its movement
                //authority, which is a safety violation rather than a normal stop. Asking
                //SUMO to stop anyway is refused ("too close to brake"), so brake instead.
                if(!(op_phase.compare(params.EMERGENCY_BRAKING_PHASE) == 0 || op_phase.compare(params.EMERGENCY_STOPPING_PHASE) == 0)){
                    op_phase = params.EMERGENCY_BRAKING_PHASE;
                }
            }

            else {
                op_phase = params.DECELERATING_PHASE;
                requestStopAt(newestWOM.getLMA());
            }

        }

        else {
            //set the operational phase to emergency braking, only if it is not in emergency braking or stopping
            if(!(op_phase.compare(params.EMERGENCY_BRAKING_PHASE) == 0 || op_phase.compare(params.EMERGENCY_STOPPING_PHASE) == 0)){
                op_phase = params.EMERGENCY_BRAKING_PHASE;
            }
        }

    }

    //allows a train to stop for dwell time or emergency stopping time
    if(mobility->getSpeed() <= 1 && (op_phase.compare(params.DECELERATING_PHASE) == 0)){
        traci->vehicle(trainID).setSpeed(-1);
    }


    //condition to start STOPPING
    if(mobility->getSpeed() == 0 && op_phase.compare(params.DECELERATING_PHASE) == 0){
        op_phase = params.STOPPING_PHASE;
    }


    //condition to start emergency braking

        if(op_phase.compare(params.EMERGENCY_BRAKING_PHASE) == 0 && traci->vehicle(trainID).getDeccel() == params.decel){
            traci->vehicle(trainID).setDeccel(params.emergency_decel); //set the deceleration to emergency braking
            double emerg_braking_time = ceil(mobility->getSpeed() / traci->vehicle(trainID).getDeccel());
            traci->vehicle(trainID).slowDown(0, emerg_braking_time);
        }


        //condition to start emergency stopping
        if(mobility->getSpeed() == 0 && op_phase.compare(params.EMERGENCY_BRAKING_PHASE) == 0){

            op_phase = params.EMERGENCY_STOPPING_PHASE;
            traci->vehicle(trainID).setSpeed(-1);
            traci->vehicle(trainID).slowDown(0, params.emergencyStopTime);
        }


    //condition to adjust speed
    //An expired WOM must not drive the train: while the wayside link is timed out the held
    //WOM would otherwise keep commanding the cruising speed and cancel the fail-safe braking.
    if(newestWOM.getAdjustSpeed() && !inWOMTimeout){
        double Vcur = mobility->getSpeed();
        double Vdesired = newestWOM.getDesiredSpeed();
        double adjust_speed_time;

        if(Vcur > Vdesired){
            adjust_speed_time = (Vcur - Vdesired) / traci->vehicle(trainID).getDeccel();
        }

        else if(Vdesired > Vcur){
            adjust_speed_time = (Vdesired - Vcur) / traci->vehicle(trainID).getAccel();
        }

        traci->vehicle(trainID).slowDown(Vdesired, adjust_speed_time);
    }


    //condition to start misbehaving by changing speed
    if(op_phase.compare(params.CRUISING_PHASE) == 0 && attackType.compare("CHANGE_SPEED") == 0 && randomNumber() < attackProbability){
        double rand = randomNumber() * (speedChangeMaxPercentage - speedChangeMinPercentage) + speedChangeMinPercentage;
        double currSpeed = mobility->getSpeed();

        int decider = ((randomNumber()*10 + 2) / 1);

        if (decider % 2 == 0){
            traci->vehicle(trainID).slowDown(currSpeed * (1 + (rand/100)), 1);
        }
        else {
            traci->vehicle(trainID).slowDown(currSpeed * (1 - (rand/100)), 1);
        }

    }


    CBTCBaseApplLayer::handlePositionUpdate(obj);

}


void Train11p::setNewestWOM(WaysideOperationalMessage wom){
    newestWOM = wom;
}


//Keep only this train's entry from a spec that lists every train, so that the segments
//do not depend on the order in which TraCI happens to create the node modules.
//  spec: "train_east=E_west_E:0:2000,E_main_E:2000:3000; train_west=E_east_W:5000:3000,..."
void Train11p::loadRouteSegments(const std::string& spec)
{
    routeSegments.clear();
    if (spec.empty()) return;

    std::stringstream trains(spec);
    std::string entry;
    while (std::getline(trains, entry, ';')) {
        size_t equals = entry.find('=');
        if (equals == std::string::npos) continue;

        std::string vehicleId = entry.substr(0, equals);
        size_t begin = vehicleId.find_first_not_of(" \t");
        if (begin == std::string::npos) continue;
        size_t end = vehicleId.find_last_not_of(" \t");
        vehicleId = vehicleId.substr(begin, end - begin + 1);
        if (vehicleId.compare(trainID) != 0) continue;

        std::stringstream segments(entry.substr(equals + 1));
        std::string segment;
        while (std::getline(segments, segment, ',')) {
            size_t first = segment.find(':');
            size_t second = segment.find(':', first + 1);
            if (first == std::string::npos || second == std::string::npos) continue;

            std::string edgeId = segment.substr(0, first);
            size_t edgeBegin = edgeId.find_first_not_of(" \t");
            if (edgeBegin == std::string::npos) continue;
            size_t edgeEnd = edgeId.find_last_not_of(" \t");

            RouteSegment parsed;
            parsed.edgeId = edgeId.substr(edgeBegin, edgeEnd - edgeBegin + 1);
            parsed.xStart = std::stod(segment.substr(first + 1, second - first - 1));
            parsed.xEnd = std::stod(segment.substr(second + 1));
            routeSegments.push_back(parsed);
        }
        break;
    }

    if (routeSegments.empty()) {
        EV_WARN << "Train11p: no route segments matched train " << trainID
                << "; falling back to the single-edge stop logic" << std::endl;
        return;
    }

    //The first segment tells which way along the line this train runs, so the
    //direction never has to be configured separately.
    direction = (routeSegments.front().xEnd >= routeSegments.front().xStart) ? 1 : -1;
}


//Translate a position along the whole line into the SUMO edge carrying it and the
//offset along that edge. Returns false when no segment covers x.
bool Train11p::mapToEdge(double x, std::string& edgeIdOut, double& posOnEdgeOut) const
{
    for (size_t i = 0; i < routeSegments.size(); i++) {
        const RouteSegment& segment = routeSegments[i];
        double low = std::min(segment.xStart, segment.xEnd);
        double high = std::max(segment.xStart, segment.xEnd);
        if (x < low || x > high) continue;

        edgeIdOut = segment.edgeId;
        posOnEdgeOut = std::fabs(x - segment.xStart);
        return true;
    }
    return false;
}


//Ask SUMO to stop the train at a position given along the whole line.
void Train11p::requestStopAt(double x)
{
    if (!routeSegments.empty()) {
        std::string edgeId;
        double posOnEdge;
        if (mapToEdge(x, edgeId, posOnEdge)) {
            traciVehicle->stopAt(edgeId, posOnEdge, params.stopsLaneId, 100, params.dwellTime);
        }
        else {
            EV_WARN << "Train11p: position " << x << " is outside the route of " << trainID
                    << "; no stop requested" << std::endl;
        }
        return;
    }

    //legacy single-edge line: the offset along the edge is x minus the departure point
    traciVehicle->stopAt(params.stopsRoadId, x - params.Xdep, params.stopsLaneId, 100, params.dwellTime);
}


//The train may only trust its stop pattern while the wayside link keeps refreshing it.
//Once the last valid WOM is older than womTimeout the stop pattern is treated as expired
//and the train brakes, which is what turns a communication outage into an operational effect.
void Train11p::applyWOMTimeoutFailSafe(double staleness)
{
    if (womTimeout <= SIMTIME_ZERO) return; // 機能OFF: 最後のWOMを保持し続ける従来動作
    if (staleness <= womTimeout.dbl()) return;

    if (!inWOMTimeout) { // 立ち上がりだけを1件として数える
        inWOMTimeout = true;
        womTimeoutEvents++;
        if (firstWOMTimeoutTime < 0) firstWOMTimeoutTime = simTime().dbl();
    }

    //set the operational phase to emergency braking, only if it is not in emergency braking or stopping
    if (!(op_phase.compare(params.EMERGENCY_BRAKING_PHASE) == 0 || op_phase.compare(params.EMERGENCY_STOPPING_PHASE) == 0)) {
        op_phase = params.EMERGENCY_BRAKING_PHASE;
    }
}


void Train11p::finish()
{
    CBTCBaseApplLayer::finish();

    // --- Phase A evaluation metrics (research plan ch.12) ---
    recordScalar("womUpdateCount", womUpdateCount);         //受信成功=停止情報更新回数
    recordScalar("lmaUpdateCount", lmaUpdateCount);         //停止パターン更新回数
    recordScalar("dangerousLmaUpdates", dangerousLmaUpdates); //危険側更新回数
    recordScalar("maxWOMStaleness", maxWOMStaleness);       //情報鮮度の最悪値(s)
    recordScalar("lastWOMInterval", lastWOMInterval);       //最後の受信間隔(s)
    if (hasReceivedWOM) {
        recordScalar("finalWOMStaleness", (simTime() - lastWOMRcvTime).dbl());
    }

    // --- Fail-safe reaction to a lost wayside link (TS-JAM-JP-02) ---
    recordScalar("womTimeoutEvents", womTimeoutEvents);       //通信途絶によるタイムアウト回数
    recordScalar("firstWOMTimeoutTime", firstWOMTimeoutTime); //初回タイムアウト時刻(-1=発生なし)
}
