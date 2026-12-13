## CARLA plan (ground-truth crash generator)

**Verdict: rent a full Linux VM with an NVIDIA graphics-class GPU (Lambda on-demand, 1x A10 $1.29/hr or 1x A6000 $1.09/hr), run the official `carlasim/carla:0.9.16` Docker image with `-RenderOffScreen`, and run the Python client on the same VM. Don't use RunPod or Modal for CARLA tonight. A Mac-native CARLA does not exist.** Expect about $3-5 for tonight and about $9 for tomorrow's 7 h.

### Why each path
| Path | Verdict | Evidence |
|---|---|---|
| Lambda VM + Docker | **Use this.** Docker and the NVIDIA Container Toolkit come preinstalled on the default Lambda Stack image. You get a full VM with SSH, so `docker run --runtime=nvidia` works. | [Lambda containers doc](https://docs.lambdalabs.com/software/virtual-environments-and-docker-containers), [Lambda on-demand](https://docs.lambda.ai/public-cloud/on-demand/), [pricing](https://lambda.com/pricing): A10 $1.29, A6000 $1.09, A100-40GB $1.99, GH200 $2.59 per hr, plus tax |
| RunPod GPU pod | No. Docker-in-Docker is not possible on GPU pods. You would have to use `carlasim/carla` as the pod image itself and hope Vulkan is exposed. A community thread shows `vulkaninfo` failing in a pod, and I could not read a fix. | [RunPod DinD doc](https://docs.runpod.io/tutorials/pods/run-docker-in-docker), [AnswerOverflow thread](https://www.answeroverflow.com/m/1422754410542530621) |
| Modal | Not verified, so don't bet the demo on it. Modal docs describe only the CUDA stack. I found nothing confirming that the Vulkan ICD or graphics libraries are mounted, and Unreal needs them even off-screen. Optional 10-minute probe: run `nvidia-smi; ls /usr/share/vulkan/icd.d; vulkaninfo --summary` in an image built from `modal.Image.from_registry("carlasim/carla:0.9.16")`. | [Modal CUDA guide](https://modal.com/docs/guide/cuda), [Modal Blender example (CUDA/Cycles only)](https://modal.com/docs/examples/blender_video) |
| Vast.ai, Paperspace | Not checked tonight. | — |
| GCP/AWS g5 (A10G) | Works technically, but new accounts usually need a GPU quota increase first. I have not verified how long that takes, so it is too slow for tonight. | [AWS Deadline CARLA tutorial](https://docs.aws.amazon.com/deadline-cloud/latest/developerguide/tutorial-carla-simulation.html) (needs a Linux host with NVIDIA drivers, at least 16 vCPU and 64 GiB) |
| Mac native | None. PyPI `carla==0.9.16` ships only `manylinux_2_31_x86_64` and `win_amd64` wheels (I checked the PyPI JSON tonight), so even the client can't run on the M2. MetaDrive docs list Windows/Linux only ([install](https://metadrive-simulator.readthedocs.io/en/latest/install.html)). highway-env (2D, pygame) runs on a Mac, but as far as I know a crash just ends the episode with no post-crash physics (from memory, unverified). | [PyPI](https://pypi.org/project/carla/) |

**Pitfalls**, each a hypothesis to check with a probe and not to guess-and-retry:
- (1) **GPU type.** Use A10 or A6000, not A100 or H100. The datacenter compute cards have no display engine, and there are reports of Vulkan problems on them ([NVIDIA forum: A100 Vulkan](https://forums.developer.nvidia.com/t/nvidia-a100-support-vulkan/241422), not read in full).
- (2) **No GH200.** It is ARM (aarch64), and both the CARLA image and the wheels are x86_64.
- (3) **Graphics capability.** Without `NVIDIA_DRIVER_CAPABILITIES=all` (or a value that includes `graphics`), the toolkit doesn't mount `nvidia_icd.json` and Vulkan init fails ([NVIDIA toolkit docs](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/1.20.1/docker-specialized.html), [toolkit issue #191](https://github.com/NVIDIA/nvidia-container-toolkit/issues/191)).
- (4) **Image tag.** Pin `0.9.16`. The `latest` tag is the UE5 build, which uses `CarlaUnreal.sh` ([CARLA docker doc](https://carla.readthedocs.io/en/latest/build_docker/)).
- (5) **Ports.** `--net=host` uses ports 2000-2002. Keep them closed to the internet; the client runs on the VM anyway.
- (6) **X server.** Not needed for `-RenderOffScreen`.
- (7) **Client version.** The client must match the server version: `pip install carla==0.9.16`, Python 3.8-3.12 ([0.9.16 release](https://carla.org/2025/09/16/release-0.9.16)).

### Exact steps (tonight, about 60-90 min; times are estimates)
1. **Launch (5-10 min).** In the Lambda dashboard, create a 1x A10 (or A6000) instance with the default Lambda Stack image and add your SSH key. He launches it himself because it costs money.
2. **Connect and check the GPU:**
   ```
   ssh ubuntu@<IP>
   nvidia-smi && docker --version && nvidia-ctk --version
   ```
3. **Start the server (10-20 min, multi-GB pull, size not verified):**
   ```
   docker pull carlasim/carla:0.9.16
   docker run -d --name carla --runtime=nvidia --net=host \
     -e NVIDIA_VISIBLE_DEVICES=all -e NVIDIA_DRIVER_CAPABILITIES=all \
     carlasim/carla:0.9.16 bash CarlaUE4.sh -RenderOffScreen -nosound
   docker logs -f carla        # Ctrl-C once it has started; Vulkan errors show up here
   ```
4. **Client and smoke test (5 min):**
   ```
   python3 -m venv ~/v && . ~/v/bin/activate && pip install carla==0.9.16 numpy
   python -c "import carla;c=carla.Client('localhost',2000);c.set_timeout(60);print(c.get_server_version(), c.get_world().get_map().name)"
   ```
5. **Staged crash (30-60 min to get working).** Copy the draft script over and run it:
   ```
   scp /private/tmp/claude-501/s/303924361263/scratchpad/pan2/carla/stage_crash.py ubuntu@<IP>:~
   python stage_crash.py tbone 0     # also: rearend, leftturn; vary the seed
   ```
   Then make a video of each run on the VM and pull the results to the Mac:
   ```
   # on the VM, once per run (replace <run>, e.g. tbone_0)
   ffmpeg -framerate 20 -pattern_type glob -i 'out/<run>/frames/*.png' out/<run>.mp4
   # on the Mac
   rsync -av ubuntu@<IP>:~/out ./carla_out/
   ```
   (ffmpeg: `sudo apt install -y ffmpeg` if it's missing.)
6. **Shut down.** Terminate the instance when you're done; it bills while idle. Tomorrow, relaunch and repeat steps 3-5 (about 20 min), or pre-generate about 20 runs tonight and skip the VM tomorrow.

### How the script stages a crash
Plain Python API; ScenarioRunner isn't needed. Its scenarios are built around an ego agent and add setup time. Draft script: `/private/tmp/claude-501/s/303924361263/scratchpad/pan2/carla/stage_crash.py` (syntax-checked only, never run).
- **Synchronous mode.** `fixed_delta_seconds=0.05` with physics substepping (0.01 s, max 10) makes runs repeatable and keeps the physics step small.
- **Geometry.** `map.generate_waypoints` finds junctions, and `junction.get_waypoints(Driving)` lists the entry lanes.
  - T-bone: two entries with headings 80-100 deg apart.
  - Left turn: opposing entries.
  - Rear-end: the same lane with 12 m spacing.
  - Each car spawns at `entry.previous(d)`, with distances chosen so both arrive together: `dB = dA * vB / vA`.
- **Driving and impact.** Before impact the script calls `set_target_velocity(forward * v)` every tick, so the speed matches the story exactly. After the first collision event it applies `brake=1, hand_brake=True` to model the drivers braking. A run ends once both cars have been under 0.1 m/s for 2 s.
- **Camera.** A fixed `sensor.camera.rgb` at 1248x704 (FastPAN2's native size), FOV 90, 10 m high and 25 m back, pitched -30 deg, CCTV style.
- **Saved output.** All frames, plus `pre_crash.png` (impact - 1.5 s) and `at_rest.png`.
- **Ground truth.** `sensor.other.collision` on each car logs frame, `other_actor` and `normal_impulse` ([sensor ref](https://carla.readthedocs.io/ref_sensors/)). Per-tick pose, yaw, roll and speed are logged for both cars. Impact side (front/rear/left/right) comes from mapping the contact point into each car's frame with `get_inverse_matrix()`. The script also saves a `flagged` bit (roll > 45 deg or z > 3 m) and the camera pose, which you need to project rest positions into pixels for the comparison.

### Will CARLA's post-crash physics give meaningful rest positions? Partly.
- **What CARLA models.** CARLA 0.9.x vehicles are rigid PhysX bodies with no deformation. Impact energy isn't absorbed the way crumpling absorbs it, so cars may rebound, spin too much or get launched. This is a known class of Unreal vehicle problem ([UE forum: chaos vehicle crash](https://forums.unrealengine.com/t/crashing-chaos-vehicle-car-makes-it-go-all-over-the-place/1228425); [CARLA #3256](https://github.com/carla-simulator/carla/issues/3256) has "workaround unrealistic Carla phenomenas" settle code). I found no CARLA validation of crash rest positions. **Don't claim "forensically accurate".**
- **Why it still works.** CARLA is the *ground-truth world* for the demo. The test is whether the pipeline (story → caption → FastPAN2 rollouts → match to aftermath) picks the story CARLA actually ran, not whether CARLA matches real-world crush physics.
- **Mitigations:**
  - Keep speeds at 25-50 km/h.
  - Use substepping.
  - Brake after impact; otherwise cars coast.
  - Drop runs with `flagged=true`.
  - Run each scenario with 3 seeds and keep the ones where the rest pose is stable across seeds (repeatability check).
  - Compare coarse quantities only: which quadrant each car rests in (in the camera image), heading within ±30 deg, impact side.
- **Fallbacks, in order:**
  - **(a) ACCIDENT synthetic clips.** 2,211 CARLA clips labelled with time, location and type (T-bone, Head-on, Rear-end, Sideswipe, Single-vehicle), plus boxes, masks and tracklets. Real CCTV clips are also included, but frame rates run 4-50 FPS and about 2/3 are poor quality. Data is on Kaggle `picekl/accident` (needs his Kaggle login; don't sign up for him), code at github.com/accidentbench/ACCIDENT ([site](https://accidentbench.github.io/), [supplement](https://openaccess.thecvf.com/content/CVPR2026W/AUTOPILOT/supplemental/Picek_ACCIDENT_A_Benchmark_CVPRW_2026_supplemental.pdf)). Collision staging and camera placement for the synthetic set aren't described on the site.
  - **(b) Mac-native 2D top-down rigid-body sim.** Two boxes with mass, tyre friction and restitution 0.1-0.3 (for example pymunk), integrated to rest and rendered overhead with PIL. It runs on the M2, needs no GPU and takes about 1 h. The physics is cruder, but it is fully controlled and makes an honest "physics oracle".

### Sources → methods to steal → mapping
- **[CARLA Docker doc](https://carla.readthedocs.io/en/latest/build_docker/).** The official run guide. Steal: the exact headless command, the pinned tag and the `NVIDIA_DRIVER_CAPABILITIES=all` flag. Maps to steps 3-4.
- **[CARLA sensors reference](https://carla.readthedocs.io/ref_sensors/).** API reference. Steal: `CollisionEvent{actor, other_actor, normal_impulse}`, which can fire several events per tick, and the RGB camera attributes. Maps to: impulse direction gives the impact side; the first event frame gives t_impact, which anchors the caption timeline (story events timed relative to impact).
- **[ACCIDENT benchmark](https://accidentbench.github.io/).** A CVPR 2026 workshop benchmark: CCTV accident time/location/type, train on synthetic and test zero-shot on real. Steal:
  - its 5-way collision taxonomy as our "impact type" output field and LLM caption enum;
  - its three prediction targets as the comparison fields our code scores;
  - the sim-to-real protocol, for one honest slide: "tested on CARLA ground truth, then on real CCTV".
- **[Lambda on-demand docs](https://docs.lambda.ai/public-cloud/on-demand/) and [pricing](https://lambda.com/pricing).** Steal: Docker and the toolkit come preinstalled, so there's zero setup. Budget a $1.09-1.29/hr line.
- **[NVIDIA container toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/1.20.1/docker-specialized.html).** Steal: `graphics` must be in the capabilities. When Vulkan fails, check `ls /usr/share/vulkan/icd.d/nvidia_icd.json` and `vulkaninfo` before changing anything else.
- **[CARLA #3256](https://github.com/carla-simulator/carla/issues/3256).** Steal: tune physics control (damping) and tick until settled before trusting a pose. Maps to the "both cars under 0.1 m/s for 2 s" rest rule.

### 5 most valuable ideas, ranked
1. **CARLA is a second, physics-based judge next to FastPAN2.** For each story, re-run CARLA with *that story's* claimed speeds, lanes and signal timing from the same start, then compare CARLA's rest poses with the real aftermath. "World model imagines, physics engine checks": the two agreeing gives a confidence signal, and disagreeing gives "can't tell". This is our differentiator against plain video generation.
2. **Ground-truth evaluation loop.** About 20 staged CARLA crashes, each with a true story and a false counter-story, give a measured number for the demo: "picked the true story in X/20; abstained in Y". Pre-generate them tonight so tomorrow doesn't depend on the VM.
3. **Coarse, projectable scoring.** Use the camera pose to project each car's rest (x, y, yaw) into pixels. Score FastPAN2's last frame with a detector or VLM on rest quadrant, heading bin (±30 deg) and impact side, using the ACCIDENT 5-type enum. Skip fine pixel metrics: FastPAN2 has no action conditioning and its Physics-IQ is about 48.
4. **Native 1248x704 CCTV camera.** Render CARLA frames at FastPAN2's resolution from a fixed 10 m, -30 deg viewpoint, so `pre_crash.png` goes straight in as the start image with caption `viewpoint: static CCTV` and `camera: static`. No cropping, and the first frame doesn't pop.
5. **Honest abstention from simulator spread.** Rest poses across CARLA seeds, and across FastPAN2's N seeds, give a spread. If the two stories' predicted endings overlap within that spread, output "can't tell" rather than forcing a verdict ("model proposes, code decides").

**Couldn't read or verify:**
- Vast.ai, Paperspace and GCP specifics.
- Modal Vulkan support.
- How large the CARLA image is to pull.
- How the ACCIDENT synthetic set was generated.
- The resolution of the RunPod Vulkan thread.
- How long Lambda capacity takes to come up.
- The stage_crash.py script has never been run.
