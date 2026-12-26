"""가짜 CafeOS, 로봇팔, OMX, 핑키를 켠다. 자기 담당은 false로 끄고 실제 노드를 켠다.

예: ros2 launch cafe_common fake.launch.py serving:=false
OMX 없이 로봇팔이 전부 하려면: ros2 launch cafe_common fake.launch.py use_omx:=false omx:=false
"""

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.conditions import IfCondition
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def generate_launch_description():
    use_omx = ParameterValue(LaunchConfiguration('use_omx'), value_type=bool)
    items = [DeclareLaunchArgument('use_omx', default_value='true')]
    for name in ('cafeos', 'arm', 'omx', 'serving'):
        items += [
            DeclareLaunchArgument(name, default_value='true'),
            Node(package='cafe_common', executable=f'fake_{name}', output='screen',
                 parameters=[{'use_omx': use_omx}] if name == 'cafeos' else [],
                 condition=IfCondition(LaunchConfiguration(name))),
        ]
    return LaunchDescription(items)
