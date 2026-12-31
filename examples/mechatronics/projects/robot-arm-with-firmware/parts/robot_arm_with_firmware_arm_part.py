"""Arm with three motors: a mechanism of the embeddyn Lab, written when it is saved in its editor."""
from embeddyn.mechatronics.mechanism import Mechanism


class Mechanism_robot_arm_with_firmware_arm(Mechanism):
    doc = {'values': [{'name': 'reach', 'value': 250, 'unit': 'mm'}, {'name': 'payload', 'value': 0.5, 'unit': 'kg'}], 'links': [{'name': 'post', 'parts': [{'shape': 'cylinder', 'size': [160, 200, 0], 'at': [0, 100, 0], 'mass': 5, 'color': '#3a4049'}]}, {'name': 'turn', 'parent': 'post', 'joint': 'hinge', 'axis': 'y', 'at': [0, 200, 0], 'low': -86, 'high': 86, 'drive': 'torque', 'strength': 25, 'rotor': 0.03, 'damping': 0.05, 'speed': True, 'parts': [{'shape': 'cylinder', 'size': [120, 60, 0], 'at': [0, 30, 0], 'mass': 1.2, 'color': '#c9ced6'}]}, {'name': 'upper', 'parent': 'turn', 'joint': 'hinge', 'axis': 'z', 'at': [0, 80, 0], 'low': -86, 'high': 86, 'drive': 'torque', 'strength': 25, 'rotor': 0.03, 'damping': 0.05, 'speed': True, 'parts': [{'shape': 'ball', 'size': [80, 80, 80], 'at': [0, 0, 0], 'mass': 0.4, 'color': '#3a4049'}, {'shape': 'box', 'size': [50, 'reach', 50], 'at': [0, 'reach/2', 0], 'mass': 0.8, 'color': '#2f6fdf'}]}, {'name': 'fore', 'parent': 'upper', 'joint': 'hinge', 'axis': 'z', 'at': [0, 'reach', 0], 'low': -86, 'high': 86, 'drive': 'torque', 'strength': 25, 'rotor': 0.03, 'damping': 0.05, 'speed': True, 'parts': [{'shape': 'ball', 'size': [65, 65, 65], 'at': [0, 0, 0], 'mass': 0.3, 'color': '#3a4049'}, {'shape': 'box', 'size': [40, 'reach', 40], 'at': [0, 'reach/2', 0], 'mass': 0.5, 'color': '#2f6fdf'}, {'shape': 'ball', 'size': [60, 60, 60], 'at': [0, 'reach', 0], 'mass': 'payload', 'color': '#e08a2a'}]}], 'ties': []}
    inputs = ('turn_torque', 'upper_torque', 'fore_torque')
    outputs = ('turn_angle', 'turn_speed', 'upper_angle', 'upper_speed', 'fore_angle', 'fore_speed', 'power')

    def __init__(self, reach=250.0, payload=0.5, **_):
        super().__init__(reach=reach, payload=payload)
