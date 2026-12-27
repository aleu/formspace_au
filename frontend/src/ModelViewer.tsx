import { Suspense, useEffect, useMemo, useRef } from "react";
import { Canvas, useLoader, useThree } from "@react-three/fiber";
import { Grid, Html, OrbitControls } from "@react-three/drei";
import {
  Box3,
  CanvasTexture,
  Mesh,
  MeshStandardMaterial,
  PMREMGenerator,
  PlaneGeometry,
  Vector3,
} from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";

interface ModelViewerProps {
  source: string | null;
  lightPosition: [number, number, number];
  keyIntensity: number;
  environmentIntensity: number;
  showGroundPlane: boolean;
  groundRoughness: number;
  groundOpacity: number;
  groundPositionY: number;
  showGrid: boolean;
}

function RoomEnvironmentLighting({ intensity }: { intensity: number }) {
  const { gl, scene } = useThree();

  useEffect(() => {
    const pmremGenerator = new PMREMGenerator(gl);
    const roomEnvironment = new RoomEnvironment();
    const environmentTarget = pmremGenerator.fromScene(roomEnvironment, 0.04);
    const previousEnvironment = scene.environment;
    const previousIntensity = scene.environmentIntensity;
    roomEnvironment.dispose();
    scene.environment = environmentTarget.texture;

    return () => {
      scene.environment = previousEnvironment;
      scene.environmentIntensity = previousIntensity;
      environmentTarget.dispose();
      pmremGenerator.dispose();
    };
  }, [gl, scene]);

  useEffect(() => {
    scene.environmentIntensity = intensity;
  }, [intensity, scene]);

  return null;
}

function LoadedModel({ source }: { source: string }) {
  const gltf = useLoader(GLTFLoader, source, (loader) => {
    loader.setWithCredentials(true);
  });
  useEffect(() => {
    gltf.scene.traverse((object) => {
      if (object instanceof Mesh) object.castShadow = true;
    });
  }, [gltf.scene]);
  const { center, scale } = useMemo(() => {
    const bounds = new Box3().setFromObject(gltf.scene);
    const size = bounds.getSize(new Vector3());
    const largestSide = Math.max(size.x, size.y, size.z) || 1;
    return {
      center: bounds.getCenter(new Vector3()),
      scale: 2.8 / largestSide,
    };
  }, [gltf.scene]);
  return (
    <group scale={scale}>
      <group position={center.clone().negate()}>
        <primitive object={gltf.scene} />
      </group>
    </group>
  );
}

function StudioGroundPlane({
  visible,
  roughness,
  opacity,
  positionY,
}: {
  visible: boolean;
  roughness: number;
  opacity: number;
  positionY: number;
}) {
  const { scene } = useThree();
  const groundPlane = useRef<Mesh | null>(null);

  useEffect(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 512;
    canvas.height = 512;
    const context = canvas.getContext("2d");
    if (!context) throw new Error("Unable to create the ground plane alpha map.");

    const gradient = context.createRadialGradient(256, 256, 0, 256, 256, 256);
    gradient.addColorStop(0, "#ffffff");
    gradient.addColorStop(0.35, "#ffffff");
    gradient.addColorStop(1, "#000000");
    context.fillStyle = gradient;
    context.fillRect(0, 0, canvas.width, canvas.height);

    const alphaMap = new CanvasTexture(canvas);
    const geometry = new PlaneGeometry(18, 18);
    const material = new MeshStandardMaterial({
      alphaMap,
      color: 0xcccccc,
      depthWrite: false,
      metalness: 0,
      opacity,
      roughness,
      transparent: true,
    });
    const plane = new Mesh(geometry, material);
    plane.position.y = positionY;
    plane.rotation.x = -Math.PI / 2;
    plane.receiveShadow = true;
    plane.visible = visible;
    scene.add(plane);
    groundPlane.current = plane;

    return () => {
      scene.remove(plane);
      geometry.dispose();
      material.dispose();
      alphaMap.dispose();
      groundPlane.current = null;
    };
  }, [scene]);

  useEffect(() => {
    const plane = groundPlane.current;
    if (!plane) return;
    plane.visible = visible;
    plane.position.y = positionY;
    const material = plane.material as MeshStandardMaterial;
    material.roughness = roughness;
    material.opacity = opacity;
  }, [visible, roughness, opacity, positionY]);

  return null;
}

export default function ModelViewer({
  source,
  lightPosition,
  keyIntensity,
  environmentIntensity,
  showGroundPlane,
  groundRoughness,
  groundOpacity,
  groundPositionY,
  showGrid,
}: ModelViewerProps) {
  return (
    <Canvas
      camera={{ position: [4, 3, 5], fov: 36, near: 0.1, far: 100 }}
      dpr={[1, 1.75]}
      gl={{ antialias: true, alpha: false }}
      shadows
      style={{ position: "absolute", inset: 0, width: "auto", height: "auto" }}
    >
      <color attach="background" args={["#171a19"]} />
      <ambientLight intensity={1.2} />
      <directionalLight
        castShadow
        position={lightPosition}
        intensity={keyIntensity}
        shadow-bias={-0.0001}
        shadow-camera-bottom={-8}
        shadow-camera-left={-8}
        shadow-camera-right={8}
        shadow-camera-top={8}
        shadow-mapSize-height={1024}
        shadow-mapSize-width={1024}
      />
      <directionalLight position={[-5, 2, -3]} intensity={0.75} color="#a1b9ac" />
      <RoomEnvironmentLighting intensity={environmentIntensity} />
      <StudioGroundPlane
        visible={showGroundPlane}
        roughness={groundRoughness}
        opacity={groundOpacity}
        positionY={groundPositionY}
      />
      <Grid
        args={[24, 24]}
        cellColor="#343b37"
        cellSize={0.5}
        fadeDistance={16}
        fadeStrength={2}
        infiniteGrid
        sectionColor="#454e48"
        sectionSize={2}
        visible={showGrid}
      />
      {source && (
        <Suspense
          fallback={
            <Html center>
              <div className="canvas-loader"><span /> Opening model</div>
            </Html>
          }
        >
          <LoadedModel key={source} source={source} />
        </Suspense>
      )}
      <OrbitControls
        enableDamping
        makeDefault
        minDistance={2}
        maxDistance={18}
        target={[0, 0.2, 0]}
      />
    </Canvas>
  );
}
