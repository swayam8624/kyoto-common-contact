cmake_minimum_required(VERSION 3.16)
project(GaiaIndependentCPU LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
find_package(Eigen3 3.4.0 EXACT CONFIG REQUIRED)
find_package(TBB CONFIG REQUIRED)
find_package(embree 3 CONFIG REQUIRED)
find_package(OpenMP REQUIRED)
set(M "${GAIA_SOURCE}/Simulator/Modules")
set(D "${GAIA_SOURCE}/Simulator/3rdParty")
find_package(MeshFrame2 CONFIG REQUIRED PATHS "${D}/MeshFrame2/MeshFrame/cmake" NO_DEFAULT_PATH)
option(KYOTO_COMPARE "Build the strict callback comparison" OFF)
option(KYOTO_VBD_COMPILE "Compile the actual upstream VBD and detector translation units (no executable)" OFF)
option(KYOTO_VBD_LINK "Link actual upstream headless VBD executable" OFF)
set(PROBE_MAIN baseline.cpp)
if(KYOTO_COMPARE)
  set(PROBE_MAIN)
  add_library(kyoto_selector SHARED frozen/selector.cpp)
  set_target_properties(kyoto_selector PROPERTIES CXX_STANDARD 23 CXX_STANDARD_REQUIRED ON)
endif()
if(KYOTO_VBD_LINK)
  if(NOT KYOTO_COMPARE OR NOT KYOTO_VBD_COMPILE)
    message(FATAL_ERROR "VBD link requires the VBD compile and compare options")
  endif()
  # CPU .cpp subset of the pinned upstream GAIA-config.cmake module manifest.
  set(VBD_SOURCES)
  foreach(module TetMesh Parallelization SolverUtils Parameters Parser VersionTracker IO Framework Viewer CollisionDetector TriMesh VBDCloth BVH SpatialQuery)
    file(GLOB module_sources CONFIGURE_DEPENDS "${M}/${module}/*.cpp")
    list(APPEND VBD_SOURCES ${module_sources})
  endforeach()
  # These are CUDA volumetric-only helpers, not used by the cloth CPU solver.
  list(FILTER VBD_SOURCES EXCLUDE REGEX "/(GD_SolverUtilities|LineSearchUtilities|TetMeshFEMShared|TetMeshFEMGPU)\\.cpp$")
  list(SORT VBD_SOURCES)
  file(WRITE "${CMAKE_BINARY_DIR}/vbd-source-manifest.txt" "${VBD_SOURCES}\n")
  add_executable(gaia_probe vbd_run.cpp ${VBD_SOURCES}
    "${M}/common/math/constants.cpp" "${M}/common/simd/sse.cpp"
    ${MESHFRAME_SOURCE_CPP_UTILITY})
  add_subdirectory("${D}/cmake-git-version-tracking" "${CMAKE_BINARY_DIR}/version-tracking")
  target_link_libraries(gaia_probe PRIVATE cmake_git_version_tracking)
elseif(KYOTO_VBD_COMPILE)
  if(NOT KYOTO_COMPARE)
    message(FATAL_ERROR "VBD compile gate requires KYOTO_COMPARE")
  endif()
  add_library(gaia_probe OBJECT
    "${M}/VBDCloth/VBDClothPhysics.cpp"
    "${M}/CollisionDetector/ClothContactDetector.cpp")
else()
add_executable(gaia_probe
  ${PROBE_MAIN}
  "${M}/CollisionDetector/ClothContactDetector.cpp"
  "${M}/CollisionDetector/TriMeshCollisionGeometry.cpp"
  "${M}/CollisionDetector/CollisionGeometry.cpp"
  "${M}/TriMesh/TriMesh.cpp"
  "${M}/common/math/constants.cpp"
  "${M}/common/simd/sse.cpp"
  ${MESHFRAME_SOURCE_CPP_UTILITY})
endif()
target_include_directories(gaia_probe PRIVATE "${M}" "${D}/CuMatrix" ${MESHFRAME_INCLUDE_DIR})
target_compile_definitions(gaia_probe PRIVATE GAIA_NO_GUI KYOTO_CUMATRIX_HOST_ONLY)
if(NOT KYOTO_VBD_LINK)
  target_compile_definitions(gaia_probe PRIVATE KYOTO_GAIA_CLOTH_ONLY)
endif()
if(CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  target_compile_options(gaia_probe PRIVATE -ferror-limit=0)
  if(KYOTO_VBD_COMPILE)
    # Upstream Windows template headers assume delayed instantiation.
    # Keep this compatibility setting confined to the VBD port gate.
    target_compile_options(gaia_probe PRIVATE -fms-extensions -fdelayed-template-parsing -Wno-register)
    target_compile_definitions(gaia_probe PRIVATE CY_NO_INTRIN_H)
  endif()
endif()
target_link_libraries(gaia_probe PRIVATE Eigen3::Eigen TBB::tbb embree OpenMP::OpenMP_CXX ${CMAKE_DL_LIBS})
