#!/usr/bin/env python3
"""
Go2 WebSocket Relay Server

Deployed to Railway (or any cloud host). Both robot-side bridge and 
remote MCP clients connect here outbound. Messages are forwarded between
matched robot/client pairs.

Environment variables:
  - GO2_RELAY_SECRET: Shared secret for authentication
  - PORT: Server port (Railway sets this automatically)
"""

import asyncio
import json
import os
import logging
from datetime import datetime
from typing import Dict, Set
from dataclasses import dataclass, field

import websockets
from websockets.server import WebSocketServerProtocol

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Auth secret from environment
RELAY_SECRET = os.environ.get("GO2_RELAY_SECRET", "change-me-in-production")
PORT = int(os.environ.get("PORT", 8080))


@dataclass
class RobotChannel:
    """A channel for one robot with connected clients"""
    robot_id: str
    robot_ws: WebSocketServerProtocol = None
    clients: Set[WebSocketServerProtocol] = field(default_factory=set)
    last_state: dict = field(default_factory=dict)
    
    def is_robot_connected(self) -> bool:
        return self.robot_ws is not None


# Active robot channels
channels: Dict[str, RobotChannel] = {}


async def broadcast_to_clients(channel: RobotChannel, message: str):
    """Send message to all clients of a robot"""
    dead_clients = set()
    for client in channel.clients:
        try:
            await client.send(message)
        except:
            dead_clients.add(client)
    channel.clients -= dead_clients


async def handle_robot(websocket: WebSocketServerProtocol, robot_id: str):
    """Handle robot-side connection"""
    logger.info(f"🤖 Robot '{robot_id}' connected")
    
    # Create or get channel
    if robot_id not in channels:
        channels[robot_id] = RobotChannel(robot_id=robot_id)
    channel = channels[robot_id]
    
    # Only one robot connection per channel
    if channel.robot_ws is not None:
        logger.warning(f"Robot '{robot_id}' already connected, rejecting duplicate")
        await websocket.close(1008, "Robot already connected")
        return
    
    channel.robot_ws = websocket
    
    # Notify clients robot is online
    await broadcast_to_clients(channel, json.dumps({
        "type": "connection",
        "connected": True,
        "robot_id": robot_id,
        "timestamp": datetime.now().isoformat()
    }))
    
    try:
        async for message in websocket:
            # Forward all messages from robot to clients
            await broadcast_to_clients(channel, message)
            
            # Cache state updates
            try:
                msg = json.loads(message)
                if msg.get("type") in ("state", "connected"):
                    channel.last_state = msg
            except:
                pass
                
    except websockets.ConnectionClosed:
        pass
    finally:
        logger.info(f"🤖 Robot '{robot_id}' disconnected")
        channel.robot_ws = None
        
        # Notify clients robot is offline
        await broadcast_to_clients(channel, json.dumps({
            "type": "connection", 
            "connected": False,
            "robot_id": robot_id,
            "timestamp": datetime.now().isoformat()
        }))


async def handle_client(websocket: WebSocketServerProtocol, robot_id: str):
    """Handle client-side connection"""
    logger.info(f"👤 Client connected for robot '{robot_id}'")
    
    # Create or get channel
    if robot_id not in channels:
        channels[robot_id] = RobotChannel(robot_id=robot_id)
    channel = channels[robot_id]
    
    channel.clients.add(websocket)
    
    # Send current robot status
    await websocket.send(json.dumps({
        "type": "connection",
        "connected": channel.is_robot_connected(),
        "robot_id": robot_id,
        "timestamp": datetime.now().isoformat()
    }))
    
    try:
        async for message in websocket:
            # Forward commands from client to robot
            if channel.robot_ws is not None:
                try:
                    await channel.robot_ws.send(message)
                except:
                    await websocket.send(json.dumps({
                        "type": "error",
                        "error": "Robot connection lost"
                    }))
            else:
                await websocket.send(json.dumps({
                    "type": "error",
                    "error": "Robot not connected"
                }))
                
    except websockets.ConnectionClosed:
        pass
    finally:
        logger.info(f"👤 Client disconnected from robot '{robot_id}'")
        channel.clients.discard(websocket)


async def handle_connection(websocket: WebSocketServerProtocol):
    """Handle new WebSocket connection"""
    try:
        # First message must be auth
        auth_msg = await asyncio.wait_for(websocket.recv(), timeout=10)
        auth = json.loads(auth_msg)
        
        # Validate auth
        if auth.get("type") != "auth":
            await websocket.close(1002, "First message must be auth")
            return
            
        if auth.get("token") != RELAY_SECRET:
            logger.warning(f"Auth failed from {websocket.remote_address}")
            await websocket.close(1008, "Invalid token")
            return
        
        role = auth.get("role")  # "robot" or "client"
        robot_id = auth.get("robot_id", "default")
        
        if role == "robot":
            await handle_robot(websocket, robot_id)
        elif role == "client":
            await handle_client(websocket, robot_id)
        else:
            await websocket.close(1002, "Invalid role")
            
    except asyncio.TimeoutError:
        await websocket.close(1002, "Auth timeout")
    except json.JSONDecodeError:
        await websocket.close(1002, "Invalid JSON")
    except Exception as e:
        logger.error(f"Connection error: {e}")
        await websocket.close(1011, str(e))


async def health_check():
    """Periodic health logging"""
    while True:
        await asyncio.sleep(60)
        robot_count = sum(1 for c in channels.values() if c.is_robot_connected())
        client_count = sum(len(c.clients) for c in channels.values())
        logger.info(f"📊 Status: {robot_count} robots, {client_count} clients, {len(channels)} channels")


async def main():
    logger.info(f"🚀 Go2 Relay Server starting on port {PORT}")
    logger.info(f"🔐 Auth {'ENABLED' if RELAY_SECRET != 'change-me-in-production' else 'WARNING: using default secret!'}")
    
    # Start health check task
    asyncio.create_task(health_check())
    
    # Start WebSocket server
    async with websockets.serve(handle_connection, "0.0.0.0", PORT):
        logger.info(f"✅ Relay server running on ws://0.0.0.0:{PORT}")
        await asyncio.Future()  # Run forever


if __name__ == "__main__":
    asyncio.run(main())
