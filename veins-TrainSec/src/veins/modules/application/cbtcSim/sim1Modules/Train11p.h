#pragma once

#include "veins/modules/application/cbtcSim/base80211p/CBTCBaseApplLayer.h"
#include "veins/modules/application/cbtcSim/sim1Modules/sim1Parameters.h"

#include <iostream>
#include <fstream>


namespace veins {

static SIM1Parameters params;

class VEINS_API Train11p : public CBTCBaseApplLayer {

public:
    void initialize(int stage) override;
    void finish() override;


private:
    std::string trainID;
    WaysideOperationalMessage newestWOM;

private:
    //One SUMO edge and the span of the line it carries. xEnd < xStart means the edge
    //runs in the -x direction, so the offset along it is measured back from xStart.
    struct RouteSegment {
        std::string edgeId;
        double xStart;
        double xEnd;
    };
    std::vector<RouteSegment> routeSegments;
    int direction = 1; //+1 = travelling towards larger x, -1 = towards smaller x

    void setNewestWOM(WaysideOperationalMessage wom);
    void applyWOMTimeoutFailSafe(double staleness);
    void loadRouteSegments(const std::string& spec);
    bool mapToEdge(double x, std::string& edgeIdOut, double& posOnEdgeOut) const;
    void requestStopAt(double x);


protected:
    void onWOM(WaysideOperationalMessage* wom) override;
    void handleSelfMsg(cMessage* msg) override;
    void handlePositionUpdate(cObject* obj) override;


protected:

    std::string op_phase; //train's current operational phase
    double max_spd_stp_dist; //the distance covered while stopping a train operating with maximum speed using maximum service braking deceleration

    // --- Phase A evaluation metrics (research plan ch.12) ---
    // Information freshness: how stale the train's control info (last WOM) is.
    simtime_t lastWOMRcvTime;    //time of the last WOM reception addressed to this train
    bool hasReceivedWOM;         //whether any WOM has been received yet
    double maxWOMStaleness;      //max age (s) of the control info observed at a control decision
    double lastWOMInterval;      //last WOM inter-arrival interval (s)
    // Stop-pattern update (driven by the LMA carried in the WOM):
    long womUpdateCount;         //number of received WOMs (= successful stop-info updates)
    long lmaUpdateCount;         //number of times the LMA (stop pattern) actually changed
    long dangerousLmaUpdates;    //number of updates that moved the LMA forward (potentially unsafe)
    double lastLMA;              //last LMA value seen (to detect changes)
    cOutVector womStalenessVec;  //time-series: age of control info at each position update
    cOutVector womIntervalVec;   //time-series: WOM inter-arrival interval

    // --- Fail-safe reaction to a lost wayside link (TS-JAM-JP-02) ---
    simtime_t womTimeout;         //max age of the last WOM before braking; 0 = check disabled
    bool inWOMTimeout;            //whether the train is currently past that timeout
    long womTimeoutEvents;        //number of times the timeout was entered
    double firstWOMTimeoutTime;   //time of the first timeout (-1 = never timed out)

};

} // namespace veins
