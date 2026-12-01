#include <VBDCloth/VBDClothPhysics.h>
#include <tbb/global_control.h>
#include <chrono>
#include <filesystem>
#include <iostream>
#include <stdexcept>
#include <string>

// Measure actual runStep() separately from output serialization and framework I/O.
class TimedVBD final : public GAIA::VBDClothSimulationFramework {
public:
    double solver_ms=0;
    unsigned steps=0;
    void runStep() override {
        const auto begin=std::chrono::steady_clock::now();
        GAIA::VBDClothSimulationFramework::runStep();
        solver_ms+=std::chrono::duration<double,std::milli>(std::chrono::steady_clock::now()-begin).count();
        ++steps;
    }
};

// Drive the real upstream framework, not an approximation of its integration.
int main(int argc, char** argv) {
    try {
        if(argc != 6) throw std::invalid_argument(
            "usage: gaia_vbd_run models.json parameters.json output frames workers");
        const int frames=std::stoi(argv[4]), workers=std::stoi(argv[5]);
        if(frames<1 || workers<1) throw std::invalid_argument("invalid experiment dimensions");
        if(std::filesystem::exists(argv[3])) throw std::runtime_error("output already exists");
        tbb::global_control limit(tbb::global_control::max_allowed_parallelism, workers);
        TimedVBD physics;
        physics.loadRunningparameters(argv[1],argv[2],argv[3]);
        auto& p=physics.physicsParams();
        p.numFrames=frames;
        p.useNewton=false;
        p.handleCollision=true;
        p.outputRecoveryState=true;
        p.outputRecoveryStateStep=1;
        p.outputRecoveryStateBinary=false;
        p.saveOutputs=true;
        p.outputStatistics=true;
        p.outputStatisticsStep=1;
        physics.pViewerParams->enableViewer=false;
        // Both arms use the same configuration and actual upstream runStep().
        physics.initialize();
        if(physics.vertexParallelGroups.empty())throw std::runtime_error("missing vertex coloring");
        auto start=std::chrono::steady_clock::now();
        physics.simulate();
        const auto stop=std::chrono::steady_clock::now();
        if(physics.frameId!=frames)throw std::runtime_error("incomplete simulation");
        if(physics.steps!=unsigned(frames))throw std::runtime_error("solver step count mismatch");
        std::cout<<"KYOTO_VBD_SOLVER_MS "<<physics.steps<<" "<<physics.solver_ms<<std::endl;
        std::cout<<"KYOTO_VBD_COMPLETE "<<physics.frameId<<" "<<workers<<" "
                 <<std::chrono::duration<double,std::milli>(stop-start).count()<<std::endl;
        return 0;
    }catch(const std::exception& e){
        std::cerr<<"VBD FAIL: "<<e.what()<<std::endl;
        return 1;
    }
}
