#!/usr/bin/env python3
"""Additional narrowly scoped VBD portability patches, after port_cpu.py."""
import pathlib
import re
import sys

root = pathlib.Path(sys.argv[1]).resolve()
modules = root / "Simulator/Modules"
mf = root / "Simulator/3rdParty/MeshFrame2/MeshFrame/MeshFrame"

def modify(path, fn):
    original=path.read_text()
    updated=fn(original)
    if original==updated:
        raise ValueError(f"no patch applied: {path}")
    path.write_text(updated)

def replace_once(s, a, b):
    if s.count(a)!=1:
        raise ValueError(f"expected one anchor: {a!r}")
    return s.replace(a,b,1)

def mesh_scalar(s):
    s=replace_once(s,"template <typename DType, typename TVertexType, typename VertexType, typename HalfEdgeType, typename TEdgeType, typename EdgeType, typename HalfFaceType, typename FaceType, typename TetType>\n\t\tclass CTMeshBase",
                     "template <typename ScalarType, typename TVertexType, typename VertexType, typename HalfEdgeType, typename TEdgeType, typename EdgeType, typename HalfFaceType, typename FaceType, typename TetType>\n\t\tclass CTMeshBase")
    s,n=re.subn(r"typedef DType\s+DType;", "typedef ScalarType DType;",s)
    if n!=1: raise ValueError("unexpected scalar typedef count")
    return s

def tet(s):
    for old,new in (
        ("Vec4BlockI GAIA::TetMeshFEM::tet(size_t i);","Vec4BlockI tet(size_t i);"),
        ("int TetMeshFEM::checkExitFaceForward(const Vec3& rayDir, int32_t tetId, int32_t incomingFaceIdCurTet,","int checkExitFaceForward(const Vec3& rayDir, int32_t tetId, int32_t incomingFaceIdCurTet,"),
        ("inline void TetMeshFEM::copyRepermutedVerts(Eigen::Matrix<FloatingType, 3, 4>& ptsPermuted3D,","inline void copyRepermutedVerts(Eigen::Matrix<FloatingType, 3, 4>& ptsPermuted3D,"),
        ("Ds.block<3, 1>(0, iCol) =","Ds.derived().template block<3, 1>(0, iCol) ="),
    ):
        # The copy declaration and definition share their prefix; restrict to class.
        if old.startswith("inline void TetMeshFEM::copyRepermutedVerts"):
            i=s.index(old)
            s=s[:i]+s[i:].replace(old,new,1)
        else:
            s=replace_once(s,old,new)
    return s

modify(mf/"TetMesh/basetmesh.h",mesh_scalar)
def static_mesh_alias(s):
    old="CTMeshStatic<DType, TVType, VType, HEType, TEType, EType, HFType, FType, TType>"
    new="CTMeshStatic<DType, TVertexType, VertexType, HalfEdgeType, TEdgeType, EdgeType, HalfFaceType, FaceType, TetType>"
    if s.count(old)!=2: raise ValueError("unexpected CTMeshStatic alias count")
    return s.replace(old,new)
modify(mf/"TetMesh/TMeshStatic.h",static_mesh_alias)
def static_dependent_base(s):
    anchor="typedef CTMeshStatic<DType, TVertexType, VertexType, HalfEdgeType, TEdgeType, EdgeType, HalfFaceType, FaceType, TetType>* Ptr;"
    declaration="using Base = CTMeshBase<DType, TVertexType, VertexType, HalfEdgeType, TEdgeType, EdgeType, HalfFaceType, FaceType, TetType>;"
    names=("mVContainer","mTContainer","mVHFArrayHandle","mVTEArrayHandle",
           "m_maxVertexId","m_nVertices","m_nTets","m_nEdges","mEContainer",
           "mFContainer","createVertexWithIndex","createTetWithIndex",
           "_construct_faces","_construct_edges","addVProp",
           "_construct_tet_orientation","_construct_tet","VertexEdge","FaceLeftHalfFace",
           "FaceRightHalfFace","HalfEdgeEdge","HalfEdgeNext","removeVProp")
    return replace_once(s,anchor,declaration+"\n\t\t\t"+"\n\t\t\t".join("using Base::"+x+";" for x in names)+"\n\t\t\t"+anchor)
modify(mf/"TetMesh/TMeshStatic.h",static_dependent_base)

def surface_dependent_base(s):
    anchor="template <typename CTetMeshStatic>\n\t\t\tvoid initialize"
    declaration="using Base = TriMesh::CMeshBase<DType, VertexType, EdgeType, FaceType, HalfEdgeType>;"
    names=("createVertexWithId","createFace","mVMap","mFIdMap","mEContainer","mVContainer","edgeHalfedge","vertexMostCcwInHalfEdge")
    s=replace_once(s,anchor,declaration+"\n\t\t\t"+"\n\t\t\t".join("using Base::"+x+";" for x in names)+"\n\t\t\tusing FIdMapPair = typename Base::FIdMapPair;\n\t\t\t"+anchor)
    old="(CTetMeshStatic::HEPtr)"
    if s.count(old)!=2: raise ValueError("unexpected surface halfedge casts")
    return s.replace(old,"(typename CTetMeshStatic::HEPtr)")
modify(mf/"TetMesh/SurfaceMesh/SurfaceMeshStatic.h",surface_dependent_base)
modify(mf/"TetMesh/VertexStatic.h",lambda s:replace_once(s,"mPVertPos->block<3, 1>(0, m_id)","mPVertPos->template block<3, 1>(0, m_id)"))


modify(modules/"TetMesh/TetMeshFEM.h",tet)
modify(modules/"VBDCloth/VBDBaseTriMesh.h",lambda s:replace_once(s,"void GAIA::VBDBaseTriMesh::clearGradient();","void clearGradient();"))
modify(modules/"SolverUtils/NewtonAssembler.h",lambda s:replace_once(s,"for (Eigen::SparseMatrix<T>::InnerIterator it(mat, col);","for (typename Eigen::SparseMatrix<T>::InnerIterator it(mat, col);"))
def headless_viewer(s):
    s=replace_once(s,'throw std::exception("Trying to call uncompiled GUI components.");',
                     'throw std::runtime_error("Trying to call uncompiled GUI components.");')
    # The disabled GUI branch contains the same frameTick definition twice.
    i=s.rfind("#else")
    if i<0: raise ValueError("missing headless Viewer branch")
    part=s[i:]
    duplicate="void GAIA::Viewer::frameTick()\n{\n\tGUINoCompliationError();\n}\n"
    if part.count(duplicate)!=2: raise ValueError("unexpected headless frameTick count")
    return s[:i]+part.replace(duplicate,"",1)
modify(modules/"Viewer/Viewer.cpp",headless_viewer)
print("Applied VBD-specific declaration/template portability fixes.")
