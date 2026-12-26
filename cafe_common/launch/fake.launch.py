"""가짜 CafeOS, 로봇팔, 핑키를 켠다. 자기 담당은 false로 끄고 실제 노드를 켠다.

예: ros2 launch cafe_common fake.launch.py serving:=false
"""

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.conditions import IfCondition
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    items = []
    for name in ('cafeos', 'arm', 'serving'):
        items += [
            DeclareLaunchArgument(name, default_value='true'),
            Node(package='cafe_common', executable=f'fake_{name}', output='screen',
                 condition=IfCondition(LaunchConfiguration(name))),
        ]
    return LaunchDescription(items)
