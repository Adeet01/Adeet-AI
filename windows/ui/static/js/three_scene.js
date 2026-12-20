/**
 * Stark Industries 3D Holographic Synthesizer
 * Three.js WebGL Hologram Viewport for Arc Reactor & 3D Models
 */

let scene, camera, renderer, controls;
let currentModelGroup = null;
let animationId = null;
let isWireframe = false;
let autoRotate = true;

const container = document.getElementById('canvasContainer');

function initThreeScene() {
    if (!container) return;

    // Scene
    scene = new THREE.Scene();
    scene.fog = new THREE.FogExp2(0x020713, 0.015);

    // Camera
    const aspect = container.clientWidth / container.clientHeight;
    camera = new THREE.PerspectiveCamera(45, aspect, 0.1, 1000);
    camera.position.set(0, 0, 35);

    // Renderer
    renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    renderer.setSize(container.clientWidth, container.clientHeight);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.2;
    container.appendChild(renderer.domElement);

    // Orbit Controls
    if (typeof THREE.OrbitControls !== 'undefined') {
        controls = new THREE.OrbitControls(camera, renderer.domElement);
        controls.enableDamping = true;
        controls.dampingFactor = 0.05;
        controls.maxDistance = 80;
        controls.minDistance = 8;
    }

    // Lighting
    const ambientLight = new THREE.AmbientLight(0x0088ff, 0.8);
    scene.add(ambientLight);

    const pointLight = new THREE.PointLight(0x00f0ff, 2.5, 100);
    pointLight.position.set(0, 5, 20);
    scene.add(pointLight);

    const coreLight = new THREE.PointLight(0x00ffff, 3.5, 50);
    coreLight.position.set(0, 0, 0);
    scene.add(coreLight);

    // Window resize listener
    window.addEventListener('resize', onWindowResize);

    // Load default Arc Reactor
    loadArcReactor();

    // Start animation loop
    animate();
}

function onWindowResize() {
    if (!container || !renderer || !camera) return;
    camera.aspect = container.clientWidth / container.clientHeight;
    camera.updateProjectionMatrix();
    renderer.setSize(container.clientWidth, container.clientHeight);
}

function clearCurrentModel() {
    if (currentModelGroup) {
        scene.remove(currentModelGroup);
        currentModelGroup.traverse(child => {
            if (child.geometry) child.geometry.dispose();
            if (child.material) {
                if (Array.isArray(child.material)) child.material.forEach(m => m.dispose());
                else child.material.dispose();
            }
        });
        currentModelGroup = null;
    }
}

/**
 * 1. Stark Industries Arc Reactor Core Model
 */
function loadArcReactor() {
    clearCurrentModel();
    currentModelGroup = new THREE.Group();

    const cyanMat = new THREE.MeshStandardMaterial({
        color: 0x00f0ff,
        emissive: 0x00e5ff,
        emissiveIntensity: 0.9,
        roughness: 0.2,
        metalness: 0.8,
        wireframe: isWireframe
    });

    const darkMetalMat = new THREE.MeshStandardMaterial({
        color: 0x111c2b,
        roughness: 0.4,
        metalness: 0.9,
        wireframe: isWireframe
    });

    const copperMat = new THREE.MeshStandardMaterial({
        color: 0xd97706,
        roughness: 0.3,
        metalness: 0.7,
        wireframe: isWireframe
    });

    // Outer Bezel Ring
    const outerTorusGeo = new THREE.TorusGeometry(10, 0.6, 16, 64);
    const outerTorus = new THREE.Mesh(outerTorusGeo, darkMetalMat);
    currentModelGroup.add(outerTorus);

    // Middle Glowing Energy Ring
    const midTorusGeo = new THREE.TorusGeometry(8.5, 0.3, 16, 64);
    const midTorus = new THREE.Mesh(midTorusGeo, cyanMat);
    currentModelGroup.add(midTorus);

    // 10 Solenoid Copper Induction Coils
    const coilGroup = new THREE.Group();
    for (let i = 0; i < 10; i++) {
        const angle = (i / 10) * Math.PI * 2;
        const coilGeo = new THREE.BoxGeometry(1.2, 2.2, 0.8);
        const coil = new THREE.Mesh(coilGeo, copperMat);
        coil.position.x = Math.cos(angle) * 8.5;
        coil.position.y = Math.sin(angle) * 8.5;
        coil.rotation.z = angle;
        coilGroup.add(coil);

        // Neon backing plate
        const glowBackGeo = new THREE.BoxGeometry(0.8, 1.8, 0.2);
        const glowBack = new THREE.Mesh(glowBackGeo, cyanMat);
        glowBack.position.copy(coil.position);
        glowBack.position.z = -0.4;
        glowBack.rotation.z = angle;
        coilGroup.add(glowBack);
    }
    currentModelGroup.add(coilGroup);
    currentModelGroup.userData.coilGroup = coilGroup;

    // Central Triangular Palladium / Vibranium Prism Core
    const triShape = new THREE.Shape();
    const r = 5.0;
    triShape.moveTo(0, r);
    triShape.lineTo(-r * 0.866, -r * 0.5);
    triShape.lineTo(r * 0.866, -r * 0.5);
    triShape.closePath();

    const extrudeSettings = { depth: 1.2, bevelEnabled: true, bevelSegments: 3, steps: 1, bevelSize: 0.4, bevelThickness: 0.4 };
    const triGeo = new THREE.ExtrudeGeometry(triShape, extrudeSettings);
    triGeo.center();
    const triMesh = new THREE.Mesh(triGeo, cyanMat);
    currentModelGroup.add(triMesh);
    currentModelGroup.userData.triMesh = triMesh;

    // Center Glowing Sphere Core
    const sphereGeo = new THREE.SphereGeometry(2.5, 32, 32);
    const sphereMat = new THREE.MeshBasicMaterial({
        color: 0xffffff,
        wireframe: false
    });
    const coreSphere = new THREE.Mesh(sphereGeo, sphereMat);
    currentModelGroup.add(coreSphere);
    currentModelGroup.userData.coreSphere = coreSphere;

    scene.add(currentModelGroup);
    playSynthChime();
}

/**
 * 2. Holographic Iron Man Mark Helmet (Polygonal Wireframe Mesh)
 */
function loadIronHelmet() {
    clearCurrentModel();
    currentModelGroup = new THREE.Group();

    const helmetMat = new THREE.MeshStandardMaterial({
        color: 0x00f0ff,
        emissive: 0x0055aa,
        emissiveIntensity: 0.8,
        wireframe: true
    });

    const goldFaceplateMat = new THREE.MeshStandardMaterial({
        color: 0xffb703,
        emissive: 0x774400,
        wireframe: true
    });

    const eyeGlowMat = new THREE.MeshBasicMaterial({
        color: 0xffffff
    });

    // Helmet Dome
    const domeGeo = new THREE.SphereGeometry(7, 24, 20, 0, Math.PI * 2, 0, Math.PI * 0.7);
    const dome = new THREE.Mesh(domeGeo, helmetMat);
    currentModelGroup.add(dome);

    // Faceplate Shield
    const faceGeo = new THREE.CylinderGeometry(5.2, 4.2, 9, 16, 8, false, 0, Math.PI);
    faceGeo.rotateY(Math.PI / 2);
    const faceplate = new THREE.Mesh(faceGeo, goldFaceplateMat);
    faceplate.position.set(0, -1, 2.5);
    currentModelGroup.add(faceplate);

    // Jaw / Chin
    const jawGeo = new THREE.ConeGeometry(4.5, 5, 8);
    jawGeo.rotateX(Math.PI);
    const jaw = new THREE.Mesh(jawGeo, helmetMat);
    jaw.position.set(0, -6, 2);
    currentModelGroup.add(jaw);

    // Glowing Eyes (Slits)
    const eyeLGeo = new THREE.BoxGeometry(1.6, 0.4, 0.5);
    eyeLGeo.rotateZ(0.2);
    const eyeL = new THREE.Mesh(eyeLGeo, eyeGlowMat);
    eyeL.position.set(-2, 0.5, 5.8);

    const eyeRGeo = new THREE.BoxGeometry(1.6, 0.4, 0.5);
    eyeRGeo.rotateZ(-0.2);
    const eyeR = new THREE.Mesh(eyeRGeo, eyeGlowMat);
    eyeR.position.set(2, 0.5, 5.8);

    currentModelGroup.add(eyeL);
    currentModelGroup.add(eyeR);

    scene.add(currentModelGroup);
    playSynthChime();
}

/**
 * 3. Quantum Torus Knot
 */
function loadTorusKnot() {
    clearCurrentModel();
    currentModelGroup = new THREE.Group();

    const mat = new THREE.MeshStandardMaterial({
        color: 0x00dfd8,
        emissive: 0x7928ca,
        emissiveIntensity: 0.9,
        wireframe: isWireframe,
        roughness: 0.1,
        metalness: 0.9
    });

    const knotGeo = new THREE.TorusKnotGeometry(7, 2.2, 120, 32, 2, 3);
    const knot = new THREE.Mesh(knotGeo, mat);
    currentModelGroup.add(knot);

    scene.add(currentModelGroup);
    playSynthChime();
}

/**
 * 4. Cyber Matrix Particle Field
 */
function loadParticleField() {
    clearCurrentModel();
    currentModelGroup = new THREE.Group();

    const particleCount = 1800;
    const geometry = new THREE.BufferGeometry();
    const positions = new Float32Array(particleCount * 3);

    for (let i = 0; i < particleCount * 3; i += 3) {
        positions[i] = (Math.random() - 0.5) * 50;
        positions[i + 1] = (Math.random() - 0.5) * 50;
        positions[i + 2] = (Math.random() - 0.5) * 50;
    }

    geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3));

    const material = new THREE.PointsMaterial({
        color: 0x00f0ff,
        size: 0.55,
        transparent: true,
        opacity: 0.85
    });

    const particles = new THREE.Points(geometry, material);
    currentModelGroup.add(particles);

    scene.add(currentModelGroup);
    playSynthChime();
}

/**
 * 5. Procedural 3D Model Synthesizer from Specification
 */
function synthesizeProceduralModel(spec) {
    if (!spec) return;
    clearCurrentModel();
    currentModelGroup = new THREE.Group();

    const primaryColor = spec.color_primary ? parseInt(spec.color_primary.replace('#', '0x')) : 0x00f0ff;
    const secondaryColor = spec.color_secondary ? parseInt(spec.color_secondary.replace('#', '0x')) : 0x0088ff;

    const mat = new THREE.MeshStandardMaterial({
        color: primaryColor,
        emissive: secondaryColor,
        emissiveIntensity: spec.glow_intensity || 1.2,
        wireframe: isWireframe,
        metalness: 0.8,
        roughness: 0.2
    });

    if (spec.type === 'torus_knot') {
        const geo = new THREE.TorusKnotGeometry(7, 2.2, 100, 24, spec.p || 2, spec.q || 3);
        currentModelGroup.add(new THREE.Mesh(geo, mat));
    } else if (spec.type === 'particle_field') {
        loadParticleField();
        return;
    } else if (spec.type === 'arc_reactor') {
        loadArcReactor();
        return;
    } else if (spec.type === 'iron_helmet') {
        loadIronHelmet();
        return;
    } else {
        // Procedural Polyhedral Matrix (Icosahedron + Outer Lattice)
        const innerGeo = new THREE.IcosahedronGeometry(7, 1);
        const innerMesh = new THREE.Mesh(innerGeo, mat);
        currentModelGroup.add(innerMesh);

        const outerMat = new THREE.MeshBasicMaterial({
            color: 0x00ffff,
            wireframe: true
        });
        const outerGeo = new THREE.DodecahedronGeometry(10, 0);
        const outerMesh = new THREE.Mesh(outerGeo, outerMat);
        currentModelGroup.add(outerMesh);
        currentModelGroup.userData.outerMesh = outerMesh;
    }

    scene.add(currentModelGroup);
    playSynthChime();
}

/**
 * Animation Loop with Holographic Breathing & Rotation
 */
function animate() {
    animationId = requestAnimationFrame(animate);

    if (controls) controls.update();

    if (currentModelGroup && autoRotate) {
        currentModelGroup.rotation.y += 0.008;

        if (currentModelGroup.userData.coilGroup) {
            currentModelGroup.userData.coilGroup.rotation.z -= 0.012;
        }
        if (currentModelGroup.userData.triMesh) {
            currentModelGroup.userData.triMesh.rotation.z += 0.015;
        }
        if (currentModelGroup.userData.outerMesh) {
            currentModelGroup.userData.outerMesh.rotation.x += 0.01;
            currentModelGroup.userData.outerMesh.rotation.z -= 0.01;
        }
        if (currentModelGroup.userData.coreSphere) {
            const time = Date.now() * 0.005;
            const scale = 1 + Math.sin(time) * 0.08;
            currentModelGroup.userData.coreSphere.scale.set(scale, scale, scale);
        }
    }

    renderer.render(scene, camera);
}

// UI Event Listeners for 3D Viewport
document.addEventListener('DOMContentLoaded', () => {
    initThreeScene();

    // Mode Selector Buttons
    document.querySelectorAll('.holo-mode-btn').forEach(btn => {
        btn.addEventListener('click', (e) => {
            document.querySelectorAll('.holo-mode-btn').forEach(b => b.classList.remove('active'));
            btn.classList.add('active');
            const modelType = btn.getAttribute('data-model');
            if (modelType === 'arc_reactor') loadArcReactor();
            else if (modelType === 'iron_helmet') loadIronHelmet();
            else if (modelType === 'torus_knot') loadTorusKnot();
            else if (modelType === 'particle_field') loadParticleField();
        });
    });

    // Wireframe Toggle
    const wireframeBtn = document.getElementById('toggleWireframe');
    if (wireframeBtn) {
        wireframeBtn.addEventListener('click', () => {
            isWireframe = !isWireframe;
            wireframeBtn.style.color = isWireframe ? 'var(--stark-cyan)' : 'var(--stark-dim)';
            if (currentModelGroup) {
                currentModelGroup.traverse(child => {
                    if (child.material && 'wireframe' in child.material) {
                        child.material.wireframe = isWireframe;
                    }
                });
            }
        });
    }

    // Auto Rotate Toggle
    const rotateBtn = document.getElementById('toggleAutoRotate');
    if (rotateBtn) {
        rotateBtn.addEventListener('click', () => {
            autoRotate = !autoRotate;
            rotateBtn.style.color = autoRotate ? 'var(--stark-cyan)' : 'var(--stark-dim)';
        });
    }

    // Reset Camera
    const resetBtn = document.getElementById('resetCamera');
    if (resetBtn) {
        resetBtn.addEventListener('click', () => {
            if (camera && controls) {
                camera.position.set(0, 0, 35);
                controls.target.set(0, 0, 0);
            }
        });
    }

    // 3D Model Prompt Synthesizer
    const gen3dBtn = document.getElementById('generate3dBtn');
    const promptInput = document.getElementById('modelPromptInput');
    if (gen3dBtn && promptInput) {
        gen3dBtn.addEventListener('click', () => {
            const prompt = promptInput.value.trim();
            if (!prompt) return;

            fetch('/api/3d/generate', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ prompt: prompt })
            })
            .then(res => res.json())
            .then(data => {
                if (data.status === 'success' && data.model) {
                    synthesizeProceduralModel(data.model);
                    appendChatMessage(`3D Model specification synthesized: ${data.model.name}. Hologram rendered.`, false);
                }
            })
            .catch(err => console.error(err));
        });

        promptInput.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') gen3dBtn.click();
        });
    }
});

// Sound Effects via Web Audio API (sci-fi confirmation chime)
function playSynthChime() {
    try {
        const AudioContext = window.AudioContext || window.webkitAudioContext;
        if (!AudioContext) return;
        const ctx = new AudioContext();
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();

        osc.type = 'sine';
        osc.frequency.setValueAtTime(587.33, ctx.currentTime); // D5
        osc.frequency.exponentialRampToValueAtTime(880, ctx.currentTime + 0.15); // A5

        gain.gain.setValueAtTime(0.08, ctx.currentTime);
        gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.35);

        osc.connect(gain);
        gain.connect(ctx.destination);

        osc.start();
        osc.stop(ctx.currentTime + 0.35);
    } catch (e) {
        // audio context blocked until user interaction
    }
}
