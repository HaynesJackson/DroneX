# SPIKE 12 Allowing User Input
[issue](https://github.com/CS361-2026-Fall-Term/DroneX/issues/10)

There is an existing demo that does most of the proven behavior. 

When right clicking robot in left tree, there is always a show window option even if no window is connected

custom windows have to be written in C. If you are attached to python, you can bring in other python packages and just do IPC (etc - use flask and the robot controller in the same script)

## tutorialish with C (unfinshed)

you need to open the project itself in a code editor, the built in stuff isn't quite enough. 

make a `plugins/robot_windows/` folder tree in the project root

make an html file in here, base code snipped


![video](WeBotsDemo.gif)
Webots C window based built in demo
```html


```

reloading the world is required after making the plugin folder

html file name needs to match the parent folder exactly (minus the .html part)


their existing demos work well, but i'm struggling to implement


### Tutorialish 2 IPC methods with python

You need to point at a python installation that has the packages (like your webserver/flask) needed by the system for it. you can change it from 
`tools > prefrences > python command`



useful code snipped for getting robots devices/prefrials

```python

num_devices = robot.getNumberOfDevices()

for i in range(num_devices):
  device = robot.getDeviceByIndex(i)
  print(f'Device {i}: {device.getName()} (Type: {device.getNodeType()})')
```


![video](PythonBasedWindow.mp4)
Webots Python based IPC with flask for a REST API controller interface

### Lessons/Results

Using C can be a lot easier with this if you are familiar, but if not, having a data layer outside of the controller is totally physically possible, and can be brought to any language required. 

Overall, the built in system can be wrangled if working hard enough, but it might be easier to just implement our own data layer on top of what is already built.

I think most of the struggle from this spike comes from not knowing how to use webots, and familiaziring myself with how making controllers and connecting to robots functions. 
Webots has a few strange "features"/pains, but for the most part it works great.


