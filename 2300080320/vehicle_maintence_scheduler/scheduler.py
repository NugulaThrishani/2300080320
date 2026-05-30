import sys
import os
import requests
from dotenv import load_dotenv, find_dotenv

# add parent folder so we can import logging_middleware
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from logging_middleware.logger import Log, get_token

load_dotenv(find_dotenv())

API_BASE = "http://4.224.186.213/evaluation-service"


def get_auth_header():
    token = get_token()
    return {"Authorization": f"Bearer {token}"}


def fetch_depots():
    Log("backend", "info", "service", "calling depots API")
    response = requests.get(f"{API_BASE}/depots", headers=get_auth_header(), timeout=10)
    response.raise_for_status()
    return response.json()["depots"]


def fetch_vehicles():
    Log("backend", "info", "service", "calling vehicles API")
    response = requests.get(f"{API_BASE}/vehicles", headers=get_auth_header(), timeout=10)
    response.raise_for_status()
    return response.json()["vehicles"]


# knapsack to pick maintenance tasks within a depot's mechanic hour budget
def knapsack(budget, vehicles):
    n = len(vehicles)
    dp = [[0] * (budget + 1) for _ in range(n + 1)]

    for i in range(1, n + 1):
        duration = vehicles[i - 1]["Duration"]
        impact = vehicles[i - 1]["Impact"]
        for hours in range(budget + 1):
            dp[i][hours] = dp[i - 1][hours]
            if hours >= duration:
                take = dp[i - 1][hours - duration] + impact
                if take > dp[i][hours]:
                    dp[i][hours] = take

    # backtrack through dp table
    selected_tasks = []
    remaining = budget
    for i in range(n, 0, -1):
        if dp[i][remaining] != dp[i - 1][remaining]:
            task_id = vehicles[i - 1]["TaskID"]
            selected_tasks.append(task_id)
            remaining -= vehicles[i - 1]["Duration"]

    return dp[n][budget], selected_tasks


def run():
    Log("backend", "info", "service", "scheduler started")

    depots = fetch_depots()
    vehicles = fetch_vehicles()

    print(f"Total vehicles: {len(vehicles)}")
    print("=" * 60)

    for depot in depots:
        depot_id = depot["ID"]
        budget = depot["MechanicHours"]

        Log("backend", "info", "service", f"running knapsack for depot {depot_id}, budget={budget}h")

        best_score, chosen_tasks = knapsack(budget, vehicles)

        print(f"\nDepot {depot_id}  |  Mechanic Hours: {budget}h")
        print(f"  Best Impact Score : {best_score}")
        print(f"  Tasks Selected    : {len(chosen_tasks)}")

        for task_id in chosen_tasks:
            v = next(x for x in vehicles if x["TaskID"] == task_id)
            print(f"    {task_id}  ({v['Duration']}h, impact={v['Impact']})")

    Log("backend", "info", "service", "scheduler done")
    print("\n" + "=" * 60)
    print("Done!")


if __name__ == "__main__":
    run()
