"""Arm of one joint: a mechanism of the embeddyn Lab, written when it is saved in its editor."""
from embeddyn.mechatronics.mechanism import Mechanism


class Mechanism_joint_with_firmware_and_an_arm_machine(Mechanism):
    doc = {'values': [{'name': 'payload', 'value': 0.5, 'unit': 'kg'}], 'links': [{'name': 'post', 'parts': [{'shape': 'cylinder', 'size': [160, 200, 0], 'at': [0, 100, 0], 'mass': 5, 'color': '#3a4049'}]}, {'name': 'arm', 'parent': 'post', 'joint': 'hinge', 'axis': 'z', 'at': [0, 280, 0], 'low': -86, 'high': 86, 'drive': 'torque', 'strength': 25, 'rotor': 0.03, 'damping': 0.05, 'speed': True, 'parts': [{'shape': 'ball', 'size': [80, 80, 80], 'at': [0, 0, 0], 'mass': 0.4, 'color': '#3a4049'}, {'shape': 'box', 'size': [50, 250, 50], 'at': [0, 125, 0], 'mass': 0.8, 'color': '#2f6fdf'}, {'shape': 'ball', 'size': [60, 60, 60], 'at': [0, 250, 0], 'mass': 'payload', 'color': '#e08a2a'}]}], 'ties': []}
    inputs = ('arm_torque',)
    outputs = ('arm_angle', 'arm_speed', 'power')

    def __init__(self, payload=0.5, **_):
        super().__init__(payload=payload)
