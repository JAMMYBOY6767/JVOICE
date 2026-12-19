# title: Newton's Cradle Momentum Transfer
import numpy as np

PARAMS = {
    "n_spheres": {"value": 5, "min": 2, "max": 10, "step": 1, "unit": "", "label": "Number of Spheres"},
    "n_pulled": {"value": 1, "min": 1, "max": 5, "step": 1, "unit": "", "label": "Spheres Pulled Back"},
    "radius": {"value": 0.025, "min": 0.01, "max": 0.05, "step": 0.001, "unit": "m", "label": "Sphere Radius"},
    "mass": {"value": 0.1, "min": 0.01, "max": 1.0, "step": 0.01, "unit": "kg", "label": "Sphere Mass"},
    "pull_distance": {"value": 0.1, "min": 0.02, "max": 0.5, "step": 0.01, "unit": "m", "label": "Pull Distance"},
    "gravity": {"value": 9.81, "min": 1.0, "max": 20.0, "step": 0.1, "unit": "m/s²", "label": "Gravity"},
    "restitution": {"value": 1.0, "min": 0.5, "max": 1.0, "step": 0.01, "unit": "", "label": "Restitution"},
    "sim_time": {"value": 5.0, "min": 1.0, "max": 20.0, "step": 0.5, "unit": "s", "label": "Simulation Time"},
}

def run(p):
    # Newton's Cradle: 1D elastic collisions with perfect momentum/energy transfer
    # Model: Event-driven simulation with exact collision resolution for equal masses
    # For equal masses with e=1: velocities swap on collision
    
    n = int(p["n_spheres"])
    n_pulled = int(p["n_pulled"])
    r = p["radius"]
    m = p["mass"]
    d = p["pull_distance"]
    g = p["gravity"]
    e = p["restitution"]
    T = p["sim_time"]
    
    # Initial positions: spheres touching at x = 0, r, 2r, ...
    x = np.array([i * 2 * r for i in range(n)], dtype=float)
    v = np.zeros(n, dtype=float)
    
    # Pull back first n_pulled spheres
    # Release from rest at displacement d (pendulum approximation)
    # Initial velocity from energy conservation: v = sqrt(2*g*h) where h = d^2/(2*L) for small angles
    # But we just impart initial velocity directly for horizontal collision model
    # For pendulum: v_max = sqrt(2*g*L*(1-cos(theta))) ≈ sqrt(g*L)*theta for small angles
    # Here we use horizontal launch speed equivalent to pull distance
    L = 1.0  # pendulum length (not in params, fixed)
    theta = d / L
    v0 = np.sqrt(g * L) * theta  # small angle approx
    
    v[:n_pulled] = -v0  # negative = leftward
    
    # Event-driven simulation
    dt = 1e-4
    max_steps = int(T / dt)
    max_steps = min(max_steps, 5000)
    dt = T / max_steps
    
    # Store trajectory
    store_every = max(1, max_steps // 2000)
    n_store = max_steps // store_every + 1
    
    t_vals = np.zeros(n_store)
    x_vals = np.zeros((n_store, n))
    v_vals = np.zeros((n_store, n))
    
    idx = 0
    t_vals[idx] = 0.0
    x_vals[idx] = x.copy()
    v_vals[idx] = v.copy()
    idx += 1
    
    for step in range(1, max_steps + 1):
        # Predict positions
        x_new = x + v * dt
        
        # Check collisions between adjacent spheres
        for i in range(n - 1):
            # Spheres touch when distance = 2r
            if x_new[i+1] - x_new[i] <= 2 * r:
                # Collision detected - resolve exactly
                # For equal masses with restitution e: v1' = v2, v2' = v1 (for e=1)
                # General: v1' = (m1*v1 + m2*v2 + m2*e*(v2-v1))/(m1+m2)
                #         v2' = (m1*v1 + m2*v2 + m1*e*(v1-v2))/(m1+m2)
                # Equal masses: v1' = v2*e + v1*(1-e)/2 + v2*(1+e)/2 ... simpler:
                vi, vj = v[i], v[i+1]
                v[i] = (vi + vj + e * (vj - vi)) / 2
                v[i+1] = (vi + vj + e * (vi - vj)) / 2
                
                # Position correction: separate to exactly touching
                overlap = 2 * r - (x_new[i+1] - x_new[i])
                if overlap > 0:
                    x_new[i] -= overlap / 2
                    x_new[i+1] += overlap / 2
        
        x = x_new
        
        if step % store_every == 0:
            t_vals[idx] = step * dt
            x_vals[idx] = x.copy()
            v_vals[idx] = v.copy()
            idx += 1
    
    t_vals = t_vals[:idx]
    x_vals = x_vals[:idx]
    v_vals = v_vals[:idx]
    
    # Compute momentum of each sphere over time
    momentum = m * v_vals  # shape (n_frames, n)
    total_momentum = np.sum(momentum, axis=1)
    total_energy = 0.5 * m * np.sum(v_vals**2, axis=1)
    
    # Summary: check if momentum transfers cleanly
    # Final momentum distribution
    final_momentum = momentum[-1]
    initial_momentum = momentum[0]
    
    # Headline: fraction of initial momentum in the last n_pulled spheres
    final_right_momentum = np.sum(final_momentum[-n_pulled:])
    initial_left_momentum = np.sum(initial_momentum[:n_pulled])
    transfer_efficiency = abs(final_right_momentum / initial_left_momentum) if abs(initial_left_momentum) > 1e-10 else 0
    
    # Middle spheres momentum (scuttling)
    middle_momentum = np.sum(np.abs(final_momentum[n_pulled:-n_pulled])) if n > 2*n_pulled else 0
    
    summary = {
        "Transfer Efficiency": round(transfer_efficiency, 4),
        "Middle Spheres Momentum": round(middle_momentum, 6),
        "Total Momentum Conserved": round(np.std(total_momentum), 6),
        "Total Energy Conserved": round(np.std(total_energy), 6),
        "Final Velocity Ratio (last/first)": round(v_vals[-1, -1] / v_vals[0, 0] if v_vals[0, 0] != 0 else 0, 4),
    }
    
    # Series: momentum of each sphere over time
    series = []
    for i in range(min(n, 6)):  # max 6 series
        series.append({
            "label": f"Sphere {i+1} Momentum",
            "unit": "kg·m/s",
            "values": momentum[:, i].tolist()
        })
    # Add total momentum
    series.append({
        "label": "Total Momentum",
        "unit": "kg·m/s",
        "values": total_momentum.tolist()
    })
    
    # Animation frames
    fps = 30
    n_frames_anim = min(len(t_vals), int(T * fps), 600)
    frame_indices = np.linspace(0, len(t_vals) - 1, n_frames_anim, dtype=int)
    
    # World bounds
    x_min = -d - r
    x_max = (n - 1) * 2 * r + d + r
    y_min = -0.1
    y_max = 0.1
    
    frames = []
    for fi in frame_indices:
        frame_shapes = []
        # Draw spheres
        for i in range(n):
            frame_shapes.append({
                "type": "circle",
                "x": float(x_vals[fi, i]),
                "y": 0.0,
                "r": float(r),
                "color": i % 6,
                "fill": True
            })
        # Draw support lines (pendulum strings)
        for i in range(n):
            frame_shapes.append({
                "type": "line",
                "x1": float(x_vals[fi, i]),
                "y1": 0.0,
                "x2": float(x_vals[fi, i]),
                "y2": 0.15,
                "color": 5
            })
        # Support bar
        frame_shapes.append({
            "type": "line",
            "x1": x_min,
            "y1": 0.15,
            "x2": x_max,
            "y2": 0.15,
            "color": 5
        })
        frames.append(frame_shapes)
    
    scene = {
        "bounds": [float(x_min), float(y_min), float(x_max), float(y_max)],
        "fps": fps,
        "frames": frames
    }
    
    return {
        "x": {"label": "Time", "unit": "s", "values": t_vals.tolist()},
        "series": series,
        "summary": summary,
        "scene": scene
    }
