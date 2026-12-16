"""
Home Brain — Agent Council

Usage:
  python3 main.py                      # run all agents + full simulated world
  python3 main.py --scenario fire
  python3 main.py --scenario intruder
  python3 main.py --scenario power
  python3 main.py --scenario water
  python3 main.py --scenario plant
  python3 main.py --scenario freezer
  python3 main.py --find-council       # find the Agent Council WhatsApp chat ID
  python3 main.py --test-omniroute     # verify OmniRoute connection
  python3 main.py --no-simulation     # agents only; physical sensors enter through the relay
"""
import asyncio
import argparse
from dotenv import load_dotenv
load_dotenv()

from bus import RedisBus
from simulation import (
    FullSimulatedWorld, SimulatedCamera,
    scenario_fire, scenario_intruder, scenario_power_overload,
    scenario_water_leak, scenario_plant_alert, scenario_freezer_temp,
)
from agents.ollama_triage import OllamaTriage
from agents.cloud_analyst import CloudAnalyst
from agents.cloud_fast import CloudFast
from agents.orchestrator import Orchestrator
from agents.vision_agent import VisionAgent
from agents.gpt_analyst import GPTAnalyst
from agents.nvidia_analyst import NvidiaAnalyst
from agents.muse_agent import MuseAgent
from comms.whatsapp import WhatsAppMessenger, find_agent_council
from agents.local_policy import local_inference_only

SCENARIOS = {
    "fire":    scenario_fire,
    "intruder": scenario_intruder,
    "power":   scenario_power_overload,
    "water":   scenario_water_leak,
    "plant":   scenario_plant_alert,
    "freezer": scenario_freezer_temp,
}


async def test_omniroute():
    from agents.inference import infer
    print("Testing OmniRoute...")
    for model in ["auto/best-fast", "gemini/gemini-3.8-flash"]:
        try:
            r, source = await infer(model, [{"role": "user", "content": "Say: ready"}], max_tokens=10)
            print(f"  {source}: {r.strip()[:60]}")
        except Exception as e:
            print(f"  {model}: ERROR {e}")


async def run(scenario: str | None = None, no_simulation: bool = False):
    bus = RedisBus()
    await bus.connect()
    print("[home-brain] Redis connected")

    whatsapp = WhatsAppMessenger()
    camera   = None if no_simulation else SimulatedCamera()

    world        = FullSimulatedWorld(bus)
    triage       = OllamaTriage(bus)
    fast_check   = CloudFast(bus)
    analyst      = CloudAnalyst(bus)
    vision       = VisionAgent(bus, camera)
    orchestrator = Orchestrator(bus, whatsapp)
    gpt          = GPTAnalyst(bus)
    nvidia       = NvidiaAnalyst(bus)
    muse         = MuseAgent(bus)

    agents = [triage, fast_check, analyst, vision, orchestrator, gpt, nvidia, muse]

    route = "local Ollama" if local_inference_only() else "gateway with local fallback"
    print(f"[home-brain] Inference routing: {route}")
    print("[home-brain] Eight roles: " + ", ".join(a.name for a in agents))
    print("[home-brain] Inputs: " + ("external sensors; physical camera adapter unavailable" if no_simulation else "simulated sensors and camera context"))

    await whatsapp.send(
        "🏠 *Agent Council online*\n"
        "━━━━━━━━━━━━━━━━━━━━━\n" +
        ("Sensors: external device relay\n" if no_simulation else "Sensors: simulated 6-room home\n") +
        "Agents: nemotron · gemini · auto/best-fast · vision · orchestrator\n"
        "Redis: connected\n"
        "_Watching. Ready._"
    )

    tasks = [asyncio.create_task(a.start()) for a in agents]
    if not no_simulation:
        tasks.append(asyncio.create_task(world.run(interval=2.0)))

    if scenario:
        await asyncio.sleep(10)
        inject = SCENARIOS.get(scenario)
        if inject:
            print(f"\n*** SCENARIO: {scenario.upper()} ***\n")
            # Pass the right args per scenario
            if scenario in ("fire", "power"):
                await inject(bus, camera)
            elif scenario == "intruder":
                await inject(bus, camera)
            elif scenario == "water":
                await inject(bus, camera)
            elif scenario == "plant":
                await inject(bus)
            elif scenario == "freezer":
                await inject(bus)

    print("[home-brain] Running. Ctrl+C to stop.")
    try:
        await asyncio.gather(*tasks)
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    except Exception as e:
        print(f"[home-brain] error: {e}")
    finally:
        world.stop()
        for t in tasks:
            t.cancel()
        await orchestrator.stop()
        await asyncio.gather(*tasks, return_exceptions=True)
        try:
            await bus.close()
        except Exception:
            pass
        print("[home-brain] Stopped.")


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario", choices=list(SCENARIOS.keys()))
    parser.add_argument("--find-council", action="store_true")
    parser.add_argument("--test-omniroute", action="store_true")
    parser.add_argument("--no-simulation", action="store_true")
    args = parser.parse_args()
    if args.no_simulation and args.scenario:
        parser.error("--no-simulation cannot be combined with a simulated --scenario")

    if args.find_council:
        await find_agent_council()
    elif args.test_omniroute:
        await test_omniroute()
    else:
        await run(scenario=args.scenario,no_simulation=args.no_simulation)


if __name__ == "__main__":
    asyncio.run(main())
