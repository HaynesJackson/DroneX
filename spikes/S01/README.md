# Ardupilot / Gazebo Spike 1


Gazebo is Linux native, macos supported, but no windows support. makes sense, as an industry tool, but could be a limiting factor for our team development speed
compiling Ardupilot alone on ubuntu took about 35 minutes, and I still had to do a second wave of compiles

![image 1](Image.png)


managed to get gazebo partially running, still needing some fixes. 


Overall, this stack seems incredibly overkill and difficult to work with. This is the stack we would use if we are trying to make a 1:1 drone solution, and this class doesn't require that. total 40min /times 2 for time spent on spike


Everything seems to have insane amounts of friction between components, as it was designed with industry in mind first, not ease of use for SITL. ROS mental models and understanding of ardupilot seem necessary to continue with this path. 



It's nice that everything is written in C++, but its difficult to see how something like this could be made so complicated. 


Good SITL solutions were found using flightgear as the simulator, but it doesn't seem like flightgear can be modded/manipulated to have sensor inputs.

## Results

Gazebo seems like overkill. I'd perfer if we didn't have to use something so complicated, and ardupilot is built for real hardware. simulating it is time consuming and painful to work with. 

Looking for a better simulation would be a good plan. 