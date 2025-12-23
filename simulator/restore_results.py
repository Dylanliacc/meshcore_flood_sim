import json
import os
from datetime import datetime

# Raw data from terminal output
raw_data = """
1/30     5        1000       312      287      560      48.8       1.6        30   🔴    31.5
2/30     5        2000       152      164      247      37.7       3.3        40   🔴    18.0
3/30     5        5000       59       74       63       21.3       8.5        50   ⚠️   8.1
4/30     5        10000      33       49       41       20.9       15.2       50   ⚠️   5.4
5/30     5        30000      26       41       38       23.2       19.2       50   ⚠️   1.8
6/30     5        60000      23       39       31       19.9       21.7       50   ⚠️   0.9
7/30     5        90000      18       33       25       18.9       27.8       50   ⚠️   0.7
8/30     5        300000     13       26       28       26.9       38.5       50   ⚠️   0.2
9/30     5        600000     7        18       20       27.8       57.1       80   ✅    0.1
10/30    5        900000     18       34       29       21.3       27.8       50   ⚠️   0.1
11/30    10       1000       611      577      3514     67.7       1.5        30   🔴    31.7
12/30    10       2000       301      337      1801     59.4       3.3        40   🔴    18.5
13/30    10       5000       137      184      708      42.8       7.3        40   🔴    10.1
14/30    10       10000      53       108      424      43.6       18.0       40   🔴    5.9
15/30    10       30000      40       102      399      43.5       25.0       40   🔴    2.2
16/30    10       60000      48       103      326      35.2       20.8       40   🔴    1.1
17/30    10       90000      32       88       328      41.4       28.1       40   🔴    1.0
18/30    10       300000     16       66       293      49.3       50.0       70   ⚠️   0.2
19/30    10       600000     32       82       295      40.0       28.1       40   🔴    0.2
"""

results = []

for line in raw_data.strip().split('\n'):
    parts = line.split()
    # Format: Progress, Nodes, Period, Gen, Sent, Coll, Loss, Reach, Health, Status, Util
    # Index:  0         1      2       3    4     5     6     7      8       9       10
    
    if len(parts) < 11:
        continue
        
    res = {
        "nodes": int(parts[1]),
        "period": int(parts[2]),
        "messages_generated": int(parts[3]),
        "packets_sent": int(parts[4]),
        "collisions": int(parts[5]),
        "loss_rate": float(parts[6]),
        "reachability_rate": float(parts[7]),
        "health_score": float(parts[8]),
        "status": parts[9],
        "channel_util": float(parts[10]),
        
        # Missing fields, fill with placeholders or calculated
        "packets_received": 0, # Not in log
        "messages_delivered": 0, # Not in log, but can back-calculate from reachability?
        "channel_busy": 0,
        "congestion_level": 0 # Not in log
    }
    results.append(res)

timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
output_file = f"out/sweep_results_{timestamp}.json"
os.makedirs("out", exist_ok=True)

with open(output_file, 'w') as f:
    json.dump(results, f, indent=2)

print(output_file)
