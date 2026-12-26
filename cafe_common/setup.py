from glob import glob

from setuptools import find_packages, setup

package_name = 'cafe_common'

setup(
    name=package_name,
    version='0.2.0',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        ('share/' + package_name + '/config', glob('config/*.yaml')),
        ('share/' + package_name + '/launch', glob('launch/*.launch.py')),
    ],
    install_requires=['setuptools'],
    extras_require={'test': ['pytest']},
    zip_safe=True,
    maintainer='cse1598',
    maintainer_email='cse1598@users.noreply.github.com',
    description='cafeOS 공용 이름, 메시지 검사, 레시피 표, 가짜 노드',
    license='TODO: License declaration',
    entry_points={
        'console_scripts': [
            'fake_kiosk = cafe_common.fake.kiosk:main',
            'fake_cafeos = cafe_common.fake.cafeos:main',
            'fake_arm = cafe_common.fake.arm:main',
            'fake_omx = cafe_common.fake.omx:main',
            'fake_serving = cafe_common.fake.serving:main',
        ],
    },
)
