(() => {
  'use strict';

  // English editorial copy for the seed and the reviewed guides in src/project-guides.json.
  // The API switches back to README excerpts when a repository or its README changes.
  // Keep this literal valid JSON. backend/seo.py reads it without executing JavaScript.
  const notes = {
    "kurocat": {
      "subtitle": "A desktop cat that reacts to your mouse and keyboard. Go fishing to feed it.",
      "tags": [
        "Desktop pets",
        "Pet care"
      ],
      "watch": "Start with the 18-second fishing demo. Watch the cat cast a line, reel in a fish and eat the catch. Then look for task updates in the AI coding companion demo.",
      "steps": [
        "Try the web demo. Type, move the mouse or pat the cat on the head to see how it reacts.",
        "In the desktop app, earn fishing rods by typing. Take the boat out and feed your catch to the cat.",
        "Pick a skin from the character gallery. Connect an AI coding tool to see how your tasks are progressing."
      ],
      "learn": "In a focus app, finishing a task could earn a treat for a pet. While a task runs, the pet’s movements can tell you how it’s going.",
      "mediaIntro": "Official clips, desktop demos, character previews and sound samples.",
      "overview": "Typing and moving the mouse keep your cat busy while you work. Take a break to go fishing and feed it, or follow a coding task through the cat’s changing reactions."
    },
    "g1-racer": {
      "subtitle": "Take the controls of a G1 robot in a six-robot race.",
      "tags": [
        "Robot racing",
        "Official preview"
      ],
      "watch": "Watch the six-robot race GIF to see how jumps and power-ups change the standings. The hardware videos show how the robots move in real life.",
      "steps": [
        "Open the official G1 Racer track preview in your browser.",
        "Steer with the arrow keys or WASD, press Space to jump and Q to use an item.",
        "Watch the Metatron motion and hardware demos to see what the robots behind the race can do."
      ],
      "learn": "A short track can make a robotics demo easier to understand. Let people feel the difference in how robots corner and jump, then compare their finishing positions.",
      "boundary": "The race is an official preview. The other training, motion and hardware clips show the underlying framework and are labeled separately.",
      "mediaIntro": "The G1 Racer GIF and additional official demos from ProtoMotions and Metatron.",
      "overview": "Follow one of the six robots into a turn. Compare where it lands with the line another racer takes to pass it. You can see how route choice and timing affect the final order."
    },
    "aora-bot": {
      "subtitle": "Give a chat or AI assistant a character with animated expressions.",
      "tags": [
        "Procedural characters",
        "Visual feedback"
      ],
      "watch": "Start with the six-character GIF. Switch between thinking and celebrating in the console to compare facial expressions and body movements.",
      "steps": [
        "Open the character console and choose a character, art style and facial features.",
        "Try thinking, sleeping and celebrating to see how the character moves.",
        "Visit the chat stream, agent roster or theme gallery to see the characters in an interface."
      ],
      "learn": "Use a thinking animation while an assistant works and a celebration when it finishes. People can tell what’s happening at a glance.",
      "boundary": "Aora Bot provides the character engine. You can build your own tasks, progression and rewards on top of it.",
      "overview": "When designing a chat assistant, try assigning distinct poses to waiting, thinking and finishing a task. Check whether the gestures make sense without a line of text."
    },
    "clawra": {
      "subtitle": "Generate selfies of the same OpenClaw character in different settings.",
      "tags": [
        "Virtual companions",
        "Visual identity"
      ],
      "watch": "Look at the selfie reference image first. It’s the starting point for each new picture. To see other outfits or locations, follow the setup instructions in the README.",
      "steps": [
        "Review the reference image and README. There’s no public web demo.",
        "Set up the skill and image service in OpenClaw, then describe an outfit, location or pose.",
        "Ask for a photo in a connected chat app to see the same character in a new setting."
      ],
      "learn": "Start with one reference portrait and vary the scene, such as a visit to a café. That helps people recognize the character across conversations.",
      "boundary": "The examples focus on consistent selfies. A continuing story or pet care system would need its own design.",
      "overview": "Keep one reference portrait and vary the location, clothes or camera angle. Compare the results to see whether the same character is recognizable at a cafe and on the beach."
    },
    "stackchan": {
      "subtitle": "A desktop robot that turns its head, makes sounds and changes expression.",
      "tags": [
        "Desktop robots",
        "Robot companions"
      ],
      "watch": "Watch the controls in the GIFs, then open the hardware overview. Compare the robot’s expressions and head movements as it speaks and waits.",
      "steps": [
        "Browse the product photos and GIFs to see how the robot moves, speaks and changes expression.",
        "Watch how it responds to touch and where it looks, then check the control examples.",
        "To try it yourself, follow the hardware setup guide and test the sounds, expressions and head movements."
      ],
      "learn": "A desktop assistant could turn toward you when it hears a command, blink while it waits and nod when it finishes.",
      "boundary": "You’ll need the hardware to try it yourself. The gallery shows the exterior, internal structure and features.",
      "overview": "Watch the small head movements and expressions that make the robot seem attentive. Notice how it turns toward a speaker before answering."
    },
    "mirofish": {
      "subtitle": "Turn source material into a simulation, watch the characters debate and read the report.",
      "tags": [
        "Multi-agent simulation",
        "Digital society"
      ],
      "watch": "Try the Wuhan University discussion or the imagined ending of Dream of the Red Chamber. Follow the source material through the conversation to the final report.",
      "steps": [
        "Open the public opinion example and explore the characters, their relationships and their conversations.",
        "To simulate your own scenario, run the project, supply background materials and describe what you want to investigate.",
        "Watch the characters respond to each other, then check the report against the simulation log."
      ],
      "learn": "When reviewing a proposal, have different characters argue for it, question it and flag practical concerns. Put their reasoning side by side.",
      "boundary": "The accuracy of any real-world predictions needs independent verification.",
      "overview": "Give simulated characters with different viewpoints the same source material. Look for disagreements that can suggest questions for a story or a research plan. These simulations cannot replace interviews."
    },
    "anatomy": {
      "subtitle": "Drag interactive models to explore how machines and algorithms work.",
      "tags": [
        "Interactive explainers",
        "Mechanical analogies"
      ],
      "watch": "Watch the rocket engine fire and see its parts come apart. Then open Hash map collisions to see how the model illustrates two keys competing for a slot.",
      "steps": [
        "Choose a rocket engine, hash map or binary search from the official collection.",
        "Drag, click or adjust a control. Watch the parts, connections and values change.",
        "Change one condition at a time and use the notes to identify the step it affects."
      ],
      "learn": "Give one variable a slider and keep the parts it affects in view. Readers can test an idea and see the result in a single gesture.",
      "overview": "Rotate a model and slow down the motion. Follow one moving part through the mechanism to test your prediction about which part will move next."
    },
    "aetherviz": {
      "subtitle": "Turn a lesson topic into a web page with a 3D model and adjustable controls.",
      "tags": [
        "3D lessons",
        "Interactive pages"
      ],
      "watch": "Find the model, controls and explanatory text in the README overview. The repository has no public web demo.",
      "steps": [
        "Check the README screenshots to see how the models, charts and controls fit together.",
        "Follow the skill instructions and enter a topic such as uniform motion to generate an HTML lesson.",
        "Open it in a browser, rotate the model and adjust the controls. Check the results against the explanation."
      ],
      "learn": "In a physics lesson, use a speed slider to update a moving ball and a displacement graph together so students can compare them.",
      "boundary": "These are public examples from the project. Results depend on the topic, model and subsequent review.",
      "overview": "Turn a lesson into a small interactive page. A learner might rotate an object, adjust one parameter and use the explanation beside the model to identify what changed."
    },
    "openmaic": {
      "subtitle": "Build an AI class from a topic or your own materials, then ask questions and practice.",
      "tags": [
        "Interactive classes",
        "Project-based learning"
      ],
      "watch": "Watch the 3D lesson, coding lesson and AI teacher demos. Notice how an explanation leads into questions and hands-on practice.",
      "steps": [
        "Try an existing class online or generate one from your own topic and materials.",
        "Ask a question about the lesson and see how the AI teacher and other characters join in.",
        "Experiment with the lesson or complete a project task, then revise your work using the feedback."
      ],
      "learn": "Show learners an example, let them change one setting and give them a small task. Each step should produce a result they can check.",
      "overview": "Compare a presentation and a question-led lesson based on the same source. Watch how the AI moves from an explanation to an exercise and when the learner gets to respond."
    },
    "cowart": {
      "subtitle": "Mark up an infinite canvas to show AI exactly where to make edits.",
      "tags": [
        "Infinite canvas",
        "Co-creation"
      ],
      "watch": "Start with the revision made from an annotated screenshot, then watch the HTML and film demos. Look for how each note points to a specific spot.",
      "steps": [
        "Open Cowart in your browser and add images, references or a brief to the canvas.",
        "Circle an area, describe the change and ask the AI to generate an image or edit the HTML.",
        "Keep versions together on the canvas for comparison. Explore the film and slide demos too."
      ],
      "learn": "Let someone circle a window and write “Make this bigger.” Keeping the reference and result side by side saves another round of explanation.",
      "overview": "For a design review, place the original next to a reference, circle the elements to change and mark what should stay. Compare the revised image with the original to check each request."
    },
    "image-blaster": {
      "subtitle": "Turn one picture into a 3D environment, object models and matching sounds.",
      "tags": [
        "Scene generation",
        "Mixed media"
      ],
      "watch": "Watch the GIF of a picture becoming an explorable 3D scene. Pick out the background and editable objects, then compare all three outputs in the README.",
      "steps": [
        "Start with the official GIF to see how the picture becomes a scene.",
        "To run it yourself, configure World Labs and FAL and put a scene image in the input folder.",
        "Generate the static environment, movable objects and sounds separately, then import them into a 3D tool or game engine."
      ],
      "learn": "Generating backgrounds, objects and sounds separately lets creators redo just the part that needs work.",
      "boundary": "The workflow uses multiple services. Check the geometry, materials and how the sounds fit the scene.",
      "overview": "Separate the sky and mountains in a concept image from a foreground object you want to move. Listen to how sound changes the sense of space as you explore the scene."
    },
    "camera-to-blender": {
      "subtitle": "Photograph an object on your phone and send the generated 3D model to Blender.",
      "tags": [
        "Photo to 3D",
        "Capture tools"
      ],
      "watch": "Follow the photo, model generation and transfer to Blender. Notice when the user confirms a choice and when the system takes over.",
      "steps": [
        "Watch the full demo in the creator’s post to see the phone and Blender working together.",
        "Start the service on the computer running Blender and connect the add-on.",
        "Take a photo in the mobile browser and remove the background if needed. Once the model is ready, tap Send to Blender."
      ],
      "learn": "Use the phone for capture and approval and the computer for generation and editing. This saves the creator a manual file transfer.",
      "boundary": "To create a model, you’ll need desktop Blender and the required model service.",
      "overview": "Take a photo of an object with a clear outline, then inspect the generated model in Blender. Pay special attention to the back and underside, which were hidden in the photo."
    },
    "earshot": {
      "subtitle": "Find sounds by description, generate variations or layer recordings into new effects.",
      "tags": [
        "Sound design",
        "Audio layers"
      ],
      "watch": "Listen to a closing door, footsteps on wood and a page turning. Compare the attack, duration and decay, then watch the launch film to see how the sounds are made.",
      "steps": [
        "Open the sound library, search for “door” or “footsteps” and listen to a few samples.",
        "To generate variations locally, describe the sound and choose an existing sample as a starting point.",
        "If nothing fits, layer clips from several recordings. Listen and adjust the mix before using it in your project."
      ],
      "learn": "Give clicks, successes and warnings their own short sounds in a game or prototype. Test them during real interactions to make sure they’re easy to tell apart.",
      "mediaIntro": "Explore the official sound catalog, audio previews and visual demos.",
      "overview": "Describe an action and its surroundings. Compare a wooden door closing softly with a metal one slamming, then listen to both effects against the same cut."
    },
    "geo-sleuth": {
      "subtitle": "Use terrain and buildings as clues to work out where a photo was taken.",
      "tags": [
        "Visual puzzles",
        "Evidence trails"
      ],
      "watch": "Watch the full geolocation GIF. In the rice field example, follow the bridge measurements, skyline overlays and camera position to see how locations are ruled out.",
      "steps": [
        "Pick the rice field, viaduct or desert ridge example and compare the original photo with the diagrams.",
        "See how measurements from bridge piers, mountain outlines and shadows line up with the map.",
        "Review the candidate locations and check which clues support the conclusion."
      ],
      "learn": "Show the evidence for each candidate side by side in a recognition or recommendation tool. Keep the source image and reasoning available for review.",
      "overview": "Use a landscape photo to practice visual reasoning. Suggest a location from the skyline and terrain, then check the hypothesis from another angle. A single similar landmark is weak evidence."
    },
    "joyai-echo": {
      "subtitle": "Generate a long film with sound or a virtual scene that responds to each move.",
      "tags": [
        "Audiovisual worlds",
        "Research models"
      ],
      "watch": "Follow a character across cuts in a long video. Then try the world model’s navigation demos to see how each input shapes the next frames.",
      "steps": [
        "Choose an Echo-LongVideo film and check whether the characters and settings stay consistent across shots.",
        "Open the Echo-WM gallery to see how navigation and interaction affect the scene.",
        "Listen for changes in ambient sound, music and speech as the picture changes."
      ],
      "learn": "In an interactive story, establish the character and setting first. Let one choice change the next scene while keeping earlier events in play.",
      "boundary": "These research demos require the corresponding models, runtime and computing resources to reproduce.",
      "overview": "For a narrative clip, track the character and voice across cuts. For an interactive demo, change direction and check that the space around you remains consistent."
    },
    "ruview": {
      "subtitle": "Explore Wi-Fi sensing research through demos that include simulated data.",
      "tags": [
        "Spatial sensing",
        "Research demos"
      ],
      "watch": "Read the presence and motion overview and check the Observatory data source. The default Demo Generator and synthetic point clouds show simulations.",
      "steps": [
        "Explore how movement affects wireless signals, then read about presence, motion, breathing and pose estimation.",
        "Open the Observatory and point cloud demos and check the active data source first.",
        "Review the hardware and sensor fusion notes. Live experiments require the appropriate sensors and backend."
      ],
      "learn": "Label readings as measured, simulated or offline and show the source alongside them so people can judge how much to trust the results.",
      "boundary": "Some pages default to demo or synthetic data. Live sensing needs dedicated hardware, and capabilities such as pose estimation have runtime and validation limits.",
      "overview": "Study how a change in a wireless signal appears on a motion graph. Check the data source before judging accuracy, since some views use recorded or simulated input."
    },
    "gh-repo-1491146784": {
      "repository": "flowith-ai/vibe-puppet",
      "subtitle": "Turn a drawing into a talking VTuber, then reuse the character in cards, shorts and stickers.",
      "watch": "When a character turns, what appears behind the hair? vibe-puppet splits the drawing into layers and fills in hidden areas. Code controls the eyes, mouth and hair separately, and a voice track drives lip sync.",
      "steps": [
        "Watch a drawing split into 13 layers and come back together as an animated character.",
        "Scroll through the gallery to compare how the same face moves in a film, a holographic card and a comic."
      ],
      "learn": "Build a set of reusable expressions and movements first. To make a new sticker or short, change the scene and timing while keeping the character recognizable.",
      "features": [
        "Keep the audio fixed and compare lip movement facing forward with the edges of the hair during a turn. This separates timing problems from gaps between layers."
      ]
    },
    "gh-repo-1163370881": {
      "repository": "ayangabryl/asciify-engine",
      "subtitle": "Turn photos and videos into ASCII art or animate the text on a button or background.",
      "watch": "Asciify arranges text in a grid. Smaller type fits more characters in the same space, bringing out finer details. The web components follow page colors and respect reduced motion preferences.",
      "steps": [
        "Find Studio on the website and choose a photo with a clear silhouette.",
        "Compare different font sizes. In Components, watch the Save button switch from loading to done."
      ],
      "learn": "Reserve a distinctive animation for a change of state. Characters can flow while a file saves and stop when it’s done, so there’s no need for another progress bar.",
      "features": [
        "Make a portrait from text. Compare sparse and dense characters at a fixed size, then shrink the type until you can see both the face and individual letters."
      ]
    },
    "gh-repo-258967860": {
      "repository": "GraphiteEditor/Graphite",
      "subtitle": "Design in 2D with layers and nodes. Change one setting to redraw an entire pattern.",
      "watch": "Place shapes as you would in a drawing app. Nodes keep track of the operations applied to them. Try combining two shapes and filling the result with dots. Edit either shape and the pattern can update along with it.",
      "steps": [
        "Open the editor from the website and draw two overlapping shapes. Try combining them or subtracting one from the other.",
        "Find an input shape in the node view. Move it and watch the final outline change."
      ],
      "learn": "Let the layer and node views share the same operations. Beginners can start with layers and open the nodes later to make broader edits. Graphite is still in early testing.",
      "features": [
        "Create a poster series from one outline. Vary dot spacing and color independently to compare compositions while preserving the structure."
      ]
    },
    "gh-repo-763195774": {
      "repository": "litecanvas/game-engine",
      "subtitle": "Prototype a browser game or interactive animation with a few lines of JavaScript.",
      "watch": "Litecanvas handles the canvas and frame updates. You decide where each object starts, how it moves over time and what to draw on each frame.",
      "steps": [
        "Open the online editor. Set a ball’s position in init and draw the ball in draw.",
        "Move the ball over time in update. Adjust the speed and then make it bounce off the edges."
      ],
      "learn": "Separate the initial state, movement rules and drawing code. The same motion can drive a ball, a character or a stream of particles.",
      "features": [
        "Start with a ball moving in one direction. Reverse its velocity at a boundary, then change its speed on click to separate drawing, collisions and input."
      ]
    },
    "gh-repo-1116340113": {
      "repository": "TrussC-org/TrussC",
      "subtitle": "Write interactive graphics and animations in C++ for desktop, mobile and the web.",
      "watch": "TrussC brings project setup, compilation and execution into one tool. Fine-tune an installation on your computer before choosing where to display it. Compatible AI tools can also observe and control the running app.",
      "steps": [
        "Set up C++20 and use the project’s build tool for your system to build trusscli.",
        "Select New project in TrussC Hub, choose a name and folder, then click RUN to open your first window."
      ],
      "learn": "Make the first result easy to reach. A graphical interface can handle setup and launch, while the same command-line tools support automation later.",
      "features": [
        "Prototype an interactive projection with a point of light that follows the mouse. Check its range and responsiveness before connecting a physical controller."
      ]
    },
    "gh-repo-1325479147": {
      "repository": "n1m21n/Infinite",
      "subtitle": "Connect sound, images and 3D effects on a canvas to create live visuals that follow the music.",
      "watch": "A block in Infinite can be a synthesizer, video or effect. Connect audio levels to a visual parameter to make music drive the picture. Map the result to a knob or MIDI controller for live performance.",
      "steps": [
        "Install the desktop app and open the music-driven visuals example in Starters.",
        "Trace the connection from sound to image. Change the modulation depth and compare the visuals over the same passage of music."
      ],
      "learn": "Teach one connection per example. Notes beside the nodes let people listen, make an adjustment and see which wire makes the difference.",
      "features": [
        "Connect the same rhythm to scale and color. Listen to each connection separately, then soften one so the downbeat has a single visual accent."
      ]
    },
    "gh-repo-86194218": {
      "repository": "noisefactorllc/noisemaker",
      "subtitle": "Chain noise, particles and filters to generate animated patterns in real time.",
      "watch": "Noisemaker offers over a hundred shader effects. Generate a texture, distort it and blend it with another. The GPU runs the chain for uses such as animated backgrounds, installations and effects editors.",
      "steps": [
        "Open the shader demo and choose a texture generator. Study the original pattern.",
        "Add a filter or mixer to your own chain and compare the textures and colors before and after."
      ],
      "learn": "Let each effect work on its own and accept the previous effect’s output. People can create many different looks with just a few familiar tools.",
      "features": [
        "Build flowing paper grain in layers. Compare the fine texture, the broad waves and the final color mix to see where each change comes from."
      ]
    },
    "gh-repo-451809672": {
      "repository": "igr/gart",
      "subtitle": "Set rules for shape, color and motion in Kotlin to generate a series of posters or short films.",
      "watch": "gȧrt brings drawing, palettes, physics simulation and video encoding together. One program can produce a whole series of prints. Vary the parameters over time and the frames become an animation.",
      "steps": [
        "In a local Kotlin environment, choose a small project from the Example directory and run it unchanged.",
        "Enable hot reload and change a palette or drawing parameter. Save and compare the result in the same window."
      ],
      "learn": "Give the palette and composition separate controls. Try a few color schemes on the same composition, pick a favorite and animate it.",
      "features": [
        "Keep the composition and change only the palette. Then animate one path and compare how the still and moving versions direct attention."
      ]
    },
    "gh-repo-1188214809": {
      "repository": "MrityunjayBhardwaj/Stave",
      "subtitle": "Code a beat and arrange a song with a timeline, drum grid and mixer.",
      "watch": "Stave pairs Strudel music code with a visual arranger. Add a drum hit to the grid and the code changes too. The timeline shows where the verse gives way to the chorus. You can even make visuals that follow the beat.",
      "steps": [
        "Open the web app, choose Full Song and press Play to hear the built-in 48-bar track.",
        "Add a drum hit in Pattern and listen as you check the code. Inspect the sections in Timeline and balance the tracks in Mixer."
      ],
      "learn": "Keep both editors in view. Programmers can type directly, and beginners can tap out a rhythm and learn from the code that appears.",
      "features": [
        "Make a four-beat loop. Keep the kick steady, shift a percussion hit by half a beat and compare the sound with the line of code that changed."
      ]
    },
    "gh-repo-1226875602": {
      "repository": "drobins25/craft",
      "subtitle": "Mark up a running web page and preview edits in Claude Code.",
      "watch": "Craft is a Claude Code plugin. It asks about the product, reads the project and proposes a plan. Pin a note to a specific element and review the preview before letting it edit the files.",
      "steps": [
        "Install the plugin and start a new Claude Code session in your project. Describe the feature with /craft.",
        "With the site running, use /craft:annotate to mark a spot and write a request. Review the preview and apply the change."
      ],
      "learn": "Attach feedback to individual elements and keep the previous version. When discussing a button’s size or spacing, everyone can see which detail is changing.",
      "features": [
        "For a mobile navigation prototype, specify the target device and most frequent action. Mark the button blocking the content and explain where it should move."
      ]
    },
    "gh-repo-887923487": {
      "repository": "dy/jz",
      "subtitle": "Compile intensive JavaScript calculations to WebAssembly and call them from your app.",
      "watch": "jz can process audio samples, image pixels and large batches of math. Keep the interface in JavaScript and compile the functions that run repeatedly. Frequent small transfers have a cost, so measure performance with your own data.",
      "steps": [
        "Open the online REPL. Pass 7 to an exported square function and check that it returns 49.",
        "Try a batch calculation of your own. Compare the results and execution time before and after compilation."
      ],
      "learn": "Give users a tiny example with a result they can verify immediately. Once they know it works, they can compare speeds on a realistic workload.",
      "features": [
        "Compare two ways to process a frame of pixels. Check that the output matches and time the entire operation, including data preparation and reading the result back."
      ]
    },
    "gh-repo-122222767": {
      "repository": "openrndr/openrndr",
      "subtitle": "Build interactive installations and generative art in Kotlin with real-time graphics.",
      "watch": "OPENRNDR provides tools for windows, graphics, color and animation. Try using the mouse position to size a circle and the clock to set its color. The finished piece can run as a standalone app.",
      "steps": [
        "Start with the OPENRNDR template, set up Kotlin and run a drawing example.",
        "Change a shape and its color. Replace a fixed value with the mouse position and move the pointer."
      ],
      "learn": "Turn a static picture into a handful of adjustable parameters. Connect each one to time or pointer movement in turn to find the most expressive interaction.",
      "features": [
        "Map the horizontal pointer position to shape size and the vertical position to repetition count. Drag diagonally to find where distinct marks turn into a continuous texture."
      ]
    },
    "gh-repo-361553015": {
      "repository": "spearwolf/twopoint5d",
      "subtitle": "Place 2D sprites in 3D space to give pixel art depth through parallax.",
      "watch": "twopoint5d draws batches of flat images with three.js. A character can walk using a sequence of sprites while scenery sits at different depths. Move the camera and the foreground slides past faster.",
      "steps": [
        "Set up compatible versions of three.js, twopoint5d and their dependencies in a web project.",
        "Place a character and two background layers at different depths. Pan the camera and adjust the distance between layers."
      ],
      "learn": "Create depth with layers and camera movement first. A few poses can bring a character to life in that space.",
      "features": [
        "Put the character, trees and mountains on separate planes and pan the camera. Check how the trees overlap the character and how slowly the mountains move."
      ]
    },
    "gh-repo-1122612880": {
      "repository": "blit386/blit386",
      "subtitle": "Animate water and day-to-night changes in a pixel game by editing one palette.",
      "watch": "BLIT386 stores a color index for each pixel. Change an entry from light blue to dark blue and every pixel using it changes together. It uses WebGPU when available and falls back to Canvas 2D.",
      "steps": [
        "Open the demo collection and watch how the water or sky changes color.",
        "Find the palette in the example project. Change one entry, then try cycling a few colors."
      ],
      "learn": "Separate what a color does from its value. A whole icon or illustration set can then change with the theme.",
      "features": [
        "Let the sky and water share a set of color indices. Swap the palette to move the scene from noon to dusk without changing its pixel shapes."
      ]
    },
    "gh-repo-510787453": {
      "repository": "pthom/imgui_bundle",
      "subtitle": "Build a tool in Python or C++ that lets people move a slider and see a calculation update.",
      "watch": "Dear ImGui Bundle combines controls, plots, image inspection and node editors. Connect a formula parameter to a slider and draw the curve beside it in real time. Some Python examples run in the browser.",
      "steps": [
        "Open Playground, choose a Python example and run it to see the interface.",
        "Change a slider’s range or the plotting formula. Run it again and drag the slider to compare the curves."
      ],
      "learn": "Keep controls and results on the same screen. When teaching a formula, let readers find the exact value where the curve changes sharply.",
      "features": [
        "Attach a threshold slider to an image filter and place the input beside the result. Drag the slider to find where details start to disappear."
      ]
    },
    "gh-repo-1477426819": {
      "repository": "brainfish-ai/motion",
      "subtitle": "Have an AI assistant describe a 3D scene in TypeScript and render it as an interactive experience.",
      "watch": "Motion SDK handles cameras, lighting, objects and physics. A developer or AI assistant defines the layout in a structured scene description. Type checks and validators flag the fields that need attention.",
      "steps": [
        "Choose Paper valley in the demo collection. See how camera movement gives four flat layers a sense of depth.",
        "Open Relit room and watch the light, shadows and apparent depth change in a single image of a room."
      ],
      "learn": "Give cameras, lights and objects independent controls. Ask the AI to move just one light and keep everything else fixed so you can judge the result.",
      "features": [
        "Keep the camera move fixed while you adjust the spacing of paper layers. Once the parallax feels right, refine the lighting and shadows."
      ]
    },
    "gh-repo-1422602820": {
      "repository": "StopBanning/toaster",
      "subtitle": "Play a song and turn its drums, bass and chords into music code you can edit and play.",
      "watch": "Toaster analyzes the beat and writes a line of Strudel code for each part it hears. The line lights up as that sound plays. It’s a useful way to study rhythm, though the arrangement may differ from the original.",
      "steps": [
        "Open the web app and click “hear it on a demo song.” You can listen without an account or microphone.",
        "Press S to choose an audio file or sound from a browser tab. Press V to switch the beat-driven visuals.",
        "Click “play code” to hear the result in the Strudel editor. Change a drum pattern and compare it with the original."
      ],
      "learn": "Let people hear the result first. Highlight each sound and its code in sync. That same approach could teach video editing or animation.",
      "features": [
        "Compare the kick hits with the original recording, then change only the instrument sound. Listen for differences caused by rhythm and by tone."
      ]
    },
    "gh-repo-1443860362": {
      "repository": "cheercheung/awesome-gpt-6-3-astra-guide-and-use-cases",
      "reviewedAt": "2026-12-28",
      "subtitle": "Explore community projects made with Astra, from games and 3D scenes to music edits.",
      "watch": "Use the gallery as an index. Two projects might use music in different ways, turning a performance into a guitar lesson or cutting multiple shots to a beat.",
      "steps": [
        "Choose a category such as video editing.",
        "Compare the previews and open an author’s original materials.",
        "Check which input files and tools that example requires."
      ],
      "learn": "Separate the source material, instructions and finished work before trying your own variation.",
      "requirements": [
        "Each author provides their own files and setup instructions. The collection itself does not run a model."
      ]
    },
    "gh-repo-13586541": {
      "repository": "ossia/score",
      "reviewedAt": "2026-12-28",
      "subtitle": "Sequence sound, images and live cues on one interactive timeline.",
      "watch": "A projection can wait for an actor to reach center stage while the sound follows a fixed beat. A score can combine both kinds of timing.",
      "steps": [
        "Add a short audio clip and find a strong beat.",
        "Place a visual change at that moment and play it back.",
        "Try triggering the change with a live signal instead."
      ],
      "learn": "Rehearse the fixed cues and the flexible ones separately to see which can follow the performer.",
      "requirements": [
        "Check which protocols your devices and software support before connecting them."
      ]
    },
    "gh-repo-723118257": {
      "repository": "grifdail/NodePainter",
      "reviewedAt": "2026-12-28",
      "subtitle": "Connect drawing, repeat and time nodes in a browser to make looping animations.",
      "watch": "Start with one petal, repeat it around a center and vary the angle. Compare the space between six petals with the space between twelve.",
      "steps": [
        "Open the editor and draw one simple shape.",
        "Repeat it and rotate each copy around a shared center.",
        "Animate one parameter and compare the first and last frames."
      ],
      "learn": "A single path and a repetition rule can generate a whole family of flowers.",
      "requirements": [
        "Use simulation when the next frame needs to carry forward a trail from the last one."
      ]
    },
    "gh-repo-1382388131": {
      "repository": "isaactoslow1313/when-do-rules",
      "reviewedAt": "2026-12-28",
      "subtitle": "Write interactions as pairs of conditions and actions for the web, micro:bit and Roblox.",
      "watch": "A button press could turn on a light or change the background of a page. Both make it easy to check whether the intended input triggered the right response.",
      "steps": [
        "Write one condition and one action.",
        "Try the rule in one supported environment.",
        "Keep the trigger and change only the response."
      ],
      "learn": "Test each rule separately before combining several behaviors.",
      "requirements": [
        "Available inputs and actions depend on the platform. Physical LEDs and pins need compatible hardware."
      ]
    },
    "gh-repo-1276131924": {
      "repository": "lolly-tools/lolly",
      "reviewedAt": "2026-12-28",
      "subtitle": "Fill a template with text, images or data to create QR codes, charts and video assets.",
      "watch": "If an event needs a poster for each entrance, test the layout with one link first. Then swap the data without rebuilding the design.",
      "steps": [
        "Pick a tool and enter one sample value.",
        "Adjust the template and preview the output.",
        "Try a second value and check the result at the final size."
      ],
      "learn": "Use the longest text and the shortest text to check a reusable design.",
      "requirements": [
        "Check the output formats and controls of the individual tool."
      ]
    },
    "gh-repo-8424040": {
      "repository": "processing/p5.js",
      "reviewedAt": "2026-12-28",
      "subtitle": "Draw and animate with JavaScript in a browser and make shapes follow the pointer.",
      "watch": "Change the center of a circle to the pointer coordinates. Clearing the canvas on each frame makes it follow the mouse. Keeping the previous frame leaves a trail.",
      "steps": [
        "Create a sketch in the p5.js Web Editor.",
        "Draw a circle at mouseX and mouseY in draw().",
        "Compare the animation with background() inside draw() and inside setup()."
      ],
      "learn": "Decide what should persist between frames before adding more shapes.",
      "requirements": [
        "Use a JavaScript-enabled browser and check which p5.js version a tutorial uses."
      ]
    },
    "gh-repo-1497050842": {
      "repository": "walidboulanouar/freefall",
      "reviewedAt": "2026-12-28",
      "subtitle": "Speak an instruction on a Mac and let Freefall find the target in the active window.",
      "watch": "Try asking it to locate a setting and stop for confirmation. Your chosen model uses the screen and the spoken request to decide where to click or type.",
      "steps": [
        "Install the macOS app and configure a model.",
        "Open a test window and ask for a single reversible action.",
        "Check the result before trying a longer sequence."
      ],
      "learn": "Describe the visible result you expect and decide where the assistant should stop.",
      "requirements": [
        "The model processes screen content. Close private windows before using a cloud service."
      ]
    },
    "gh-repo-868544226": {
      "repository": "zz-plant/stims",
      "reviewedAt": "2026-12-28",
      "subtitle": "Adjust MilkDrop visual presets while music plays and see how bass and rhythm change the image.",
      "watch": "The same drum pattern might expand a shape or slowly rotate a scene. Compare presets when choosing visuals for a show or a stream.",
      "steps": [
        "Choose a preset and play a track with a clear beat.",
        "Keep the music fixed while you switch presets.",
        "Change one control and replay the same passage."
      ],
      "learn": "Compare a quiet passage with a chorus before deciding how much motion feels right.",
      "requirements": [
        "Microphone input requires browser permission."
      ]
    },
    "gh-repo-1099326996": {
      "repository": "marcuswendt/cascade",
      "reviewedAt": "2026-12-28",
      "subtitle": "Connect TypeScript nodes to build generative designs and share selected controls in a web editor.",
      "watch": "For a series of cloudy posters, connect the shapes, colors and layout once. Expose just the cloud density and position so another person can make variations.",
      "steps": [
        "Choose a sample graph and locate its output.",
        "Follow the connections back to a shape parameter.",
        "Expose that control in the editor and try two values."
      ],
      "learn": "Test whether a few controls let someone change the design while keeping its character.",
      "requirements": [
        "Nodes using Python, external services or specialized renderers require their own environments."
      ]
    },
    "gh-repo-1249530755": {
      "repository": "Pantani/tdmcp",
      "reviewedAt": "2026-12-28",
      "subtitle": "Describe an effect to an AI assistant and inspect the resulting TouchDesigner network.",
      "watch": "For a particle effect that pulses with a beat, describe the audio source, movement and color separately. Inspect the links in the network editor as you work.",
      "steps": [
        "Connect a compatible MCP client to TouchDesigner in a blank project.",
        "Ask for a simple effect and inspect its output.",
        "Add an audio control and follow its signal through the nodes."
      ],
      "learn": "Save a working state before asking for another layer of complexity.",
      "requirements": [
        "The assistant edits the project. Start with a copy and a compatible client."
      ]
    },
    "gh-repo-81895167": {
      "repository": "css-doodle/css-doodle",
      "reviewedAt": "2026-12-28",
      "subtitle": "Use a few CSS rules to fill a grid with patterns for backgrounds and textures.",
      "watch": "Place a short line in each cell and vary its direction by row and column. Waves emerge across the grid. A little color variation gives each line a different look.",
      "steps": [
        "Open a sample showing the code beside the pattern.",
        "Change the grid size and inspect one cell.",
        "Change the rotation rule and compare the larger pattern."
      ],
      "learn": "Design a small unit first, then decide how neighboring copies should relate.",
      "requirements": [
        "Load the css-doodle component in the page to use its grid rules."
      ]
    },
    "gh-repo-1497162284": {
      "repository": "Yhmx6/YHMX",
      "reviewedAt": "2026-12-28",
      "subtitle": "Explore a personal portfolio along a fictional railway through coastal, sandy and snowy landscapes.",
      "watch": "Study the route from above, then find the same viaduct in the image gallery. The map and the images tell two parts of the same story.",
      "steps": [
        "Start with the coastal loop and find the bridge.",
        "Open its visual records and look for the same landmark.",
        "Change routes and compare the terrain with the author’s notes."
      ],
      "learn": "Reuse a recognizable landmark to guide readers between a map and a story.",
      "requirements": [
        "The full experience requires a browser with 3D graphics support."
      ]
    },
    "gh-repo-1245060445": {
      "repository": "eaviles/Ollin",
      "reviewedAt": "2026-12-28",
      "subtitle": "Draw live visuals in Swift and control them with sound or motion from an iPhone.",
      "watch": "The ring in the demo seems to breathe. Its center stays fixed while its radius grows and shrinks over time. Swift describes that pattern and Metal draws each frame.",
      "steps": [
        "Play the ring demo and watch one full cycle.",
        "From the project directory on a Mac, run swift run --package-path Examples Example-Basic-HelloCircle.",
        "Open Examples/Basic/HelloCircle/Sketch.swift, change .black to .red and run it again. Then change the amplitude of the radius and compare."
      ],
      "learn": "Get one parameter moving smoothly over time before replacing the clock with a live input.",
      "requirements": [
        "You can watch the video here. To run the sketch, use macOS 26 or later with Xcode 26 and Swift 6.3 or later."
      ],
      "features": [
        "Let the bass expand the ring or use an iPhone sensor to control direction. Play the sketch live or export a still or a video."
      ]
    },
    "gh-repo-1498647252": {
      "repository": "jordanxjason08-ironman/GitSteam",
      "reviewedAt": "2026-12-28",
      "subtitle": "Browse GitHub projects through demos, filter by use and device, and save ideas to revisit.",
      "watch": "If you want to make a music visualizer, search for one, compare styles in the previews and check each tool in the original repository.",
      "steps": [
        "Open the project filters and choose a use and a platform.",
        "Play a demo and check the project’s requirements.",
        "Look for a release matching your device or visit the repository."
      ],
      "learn": "Try describing a result instead of searching only for a tool name.",
      "requirements": [
        "Browsing and downloading do not require registration. GitHub Stars depend on the account’s sync settings."
      ]
    },
    "gh-repo-1444262544": {
      "repository": "syydaniel/awesome-code-animation",
      "reviewedAt": "2026-12-28",
      "subtitle": "Choose open-source tools for making animations and music videos by visual style.",
      "watch": "For a narrated formula, look at mathematical animation. For type that enters on the beat, compare motion graphics examples.",
      "steps": [
        "Choose a style close to your planned video.",
        "Open the linked tools and compare examples.",
        "Check their language and rendering requirements."
      ],
      "learn": "Try a short shot in each tool before committing to a workflow.",
      "requirements": [
        "Tools are installed separately. Check their licenses before using assets or publishing work."
      ]
    },
    "gh-repo-16519400": {
      "repository": "ossia/libossia",
      "reviewedAt": "2026-12-28",
      "subtitle": "Connect parameters across creative applications so one program can drive another.",
      "watch": "Map a knob in a music application to a light in a 3D scene. Name the brightness parameter, define its range and let another application change it over the network.",
      "steps": [
        "Pick an example in a familiar environment.",
        "Create a brightness parameter and send one value.",
        "Connect the receiver and watch the light as you turn the knob."
      ],
      "learn": "Use a readable name and explicit range for each parameter before adding more controls.",
      "requirements": [
        "The sender and receiver need a compatible protocol and network access to each other."
      ]
    },
    "gh-repo-1497566839": {
      "repository": "beacon-ai-labs/dsh-explore",
      "reviewedAt": "2026-12-28",
      "subtitle": "Find and preview interactive AI projects in DeepSeek Harness and adapt available examples.",
      "watch": "Compare a flight along a galaxy’s spiral arms with a puzzle that rotates fragments into a shadow. One illustrates camera motion and the other shows interaction feedback.",
      "steps": [
        "Enable the plugin in DeepSeek Harness.",
        "Search for a specific scene and preview a result.",
        "Open the available materials and try varying one interaction."
      ],
      "learn": "Compare the action the viewer takes with the visual feedback that follows.",
      "requirements": [
        "The plugin requires DeepSeek Harness. Available materials vary by entry."
      ]
    },
    "gh-repo-1453991718": {
      "repository": "Hayato1031/asobi",
      "reviewedAt": "2026-12-28",
      "subtitle": "Turn Ruby numbers and arrays into SVG patterns, loops and interactive drawings.",
      "watch": "Rotate copies of a single line around a shared point to draw a fan. Change the copy count to move from sparse ribs to a dense field of threads.",
      "steps": [
        "Run a static browser example.",
        "Change the number of copies and the rotation angle.",
        "Animate one value and check how the loop closes."
      ],
      "learn": "Keep the base shape simple and let the arrangement determine the pattern.",
      "requirements": [
        "Try ruby.wasm in the browser or install Ruby and asobi locally."
      ]
    },
    "gh-repo-1415614792": {
      "repository": "alexanderalber/penumbra",
      "reviewedAt": "2026-12-28",
      "subtitle": "Build live visuals with nodes that connect camera, audio or controller input to particles, fluids and projections.",
      "watch": "A camera can feed a tracking node whose output moves a projected shape with the audience. The graph lets you inspect each stage in isolation.",
      "steps": [
        "Open a sample graph and trace its output back to the source.",
        "Adjust a single effect and inspect the intermediate image.",
        "Test the connection to an input device before projecting."
      ],
      "learn": "Verify the tracking data before using it to drive a complex effect.",
      "requirements": [
        "Camera tracking and projection mapping require suitable equipment. Start with the on-screen preview."
      ]
    },
    "gh-repo-1502028518": {
      "repository": "lewodro/fieldwork",
      "reviewedAt": "2026-12-28",
      "subtitle": "Shape islands, grass and water in a browser and export models, height maps or wind fields.",
      "watch": "Keep the terrain seed fixed while changing height and roughness. Compare a soft hillside with a steep ridge, then move across the grass and water to see blades bend and ripples spread.",
      "steps": [
        "Choose an island preset and note its seed.",
        "Change the terrain one parameter at a time.",
        "Export the data your 3D tool needs and check the imported result."
      ],
      "learn": "Keep the seed fixed when comparing settings so you can tell what changed the terrain.",
      "requirements": [
        "Wind data needs animation logic in the target engine to reproduce the grass motion."
      ]
    },
    "gh-repo-1391835152": {
      "repository": "motionvideohq/motionvideo.xyz",
      "reviewedAt": "2026-12-28",
      "subtitle": "Study finished videos alongside the prompts used to create titles, shots and transitions with code.",
      "watch": "For a title that bounces onto a beat, find a clip with a similar rhythm and compare the prompt with its entrance, pause and rebound.",
      "steps": [
        "Choose a clip with an animated title.",
        "Watch the timing and read the prompt beside it.",
        "Rewrite one timing instruction and try it with your own tools."
      ],
      "learn": "Describe the order and duration of actions separately from the visual style.",
      "requirements": [
        "Rendering a new video requires the tools used by your chosen method."
      ]
    },
    "gh-repo-1503097259": {
      "repository": "jordanxjason08-ironman/Hackathon",
      "reviewedAt": "2026-12-28",
      "subtitle": "Find hackathons in China and online around the world. Compare registration and submission dates.",
      "watch": "Check whether you can still register and how much time your team will have to build. These deadlines answer different questions when planning a weekend.",
      "steps": [
        "Filter by location or online participation.",
        "Open an event and compare both deadlines.",
        "Verify the time zone and rules on the organizer’s page."
      ],
      "learn": "Work backward from the submission deadline to leave time for a demo.",
      "requirements": [
        "Registration and submission happen through the organizer. Check the official page for changes."
      ]
    }
  };

  // Match captions by text so that sorting or adding media never shifts a translation.
  const labels = {
    '敲键盘与摸猫头：官网在线试玩': 'Try typing and petting the cat',
    '皮肤与角色广场': 'Skins and characters',
    '网页捏猫工坊': 'Web cat creator',
    '饰品库': 'Accessories',
    'KuroCat 唯一官网 · 在线试玩及原片': 'KuroCat official site · web demo and original clips',
    'KuroCat 角色与饰品广场': 'KuroCat characters and accessories',
    'KuroCat 实机演示：左 3D 经典小黑猫午睡起床气摸头呼噜 · 右大肥鱼鲸鱼娘鼠键尾三线同动与密码捂眼': 'KuroCat in action · the 3D black cat wakes up grumpy and purrs when petted, while Whale Girl reacts to the mouse and keyboard, moves her tail and covers her eyes for passwords',
    'KuroCat 社区皮肤与角色广场：免费领养 3D/2D 社区桌宠、饰品库、网页捏猫工坊与 AI 零代码投稿': 'KuroCat community gallery · adopt free 2D and 3D pets, browse accessories, build a cat online and submit designs with AI, no coding required',
    'KuroCat v5.1.9 桌面帆船钓鱼实机演示：自动/手动绿条拉鱼、现钓现喂鲜鱼猫条幸运加持与神秘隐藏彩蛋': 'KuroCat v5.1.9 · sail and fish on your desktop, reel in a catch manually or automatically, feed the cat, try treats for luck and find a hidden Easter egg',
    'KuroCat AI 编程伴侣：连接 Agent 实时显示多会话任务进度': 'KuroCat AI coding companion · connect an agent to track progress across sessions in real time',
    'KuroCat 3D 核心特性：108 键与电竞耳机、多品种毛绒 3D 与小鱼猫牌、输密码系统级自动防偷窥': 'KuroCat 3D · 108 keys, gaming headphones, fluffy breeds, fish tags and automatic privacy when typing passwords',
    '摸头与午睡唤醒 · 9秒含音效演示': 'Head pats and waking up · 9 seconds with sound',
    '大肥鱼（鲸鱼娘） · 14秒1080P演示': 'Big Fish (Whale Girl) · 14 seconds in 1080p',
    '桌面帆船钓鱼 · 18秒1080P演示': 'Desktop sailing and fishing · 18 seconds in 1080p',
    '官网皮肤与角色广场实景预览': 'Preview the official skins and characters gallery',
    '摸头呼噜声': 'Purring when petted',
    '尾巴互动叫声': 'Meow when you touch the tail',
    '抱起互动叫声': 'Meow when picked up',
    'G1 Racer · 官方浏览器赛车预览': 'G1 Racer · official browser preview',
    '底层 Metatron 策略交互演示': 'Try the underlying Metatron control policy',
    'G1 Racer 官方预览': 'G1 Racer official preview',
    'G1 Racer 独立动作素材使用说明': 'G1 Racer standalone motion assets guide',
    'Metatron 官方策略展示页': 'Metatron control policy showcase',
    'Metatron 浏览器交互演示': 'Interactive Metatron browser demo',
    '官方媒体文件说明：racer.gif 为 Git LFS pointer': 'Official media note · racer.gif is a Git LFS pointer',
    'G1 Racer · 六机器人赛车演示动图': 'G1 Racer · six-robot race GIF',
    'ProtoMotions · 64个G1动作跟踪场景': 'ProtoMotions · 64 G1 motion tracking scenes',
    'ProtoMotions · IsaacLab、Newton、MuJoCo同步对比': 'ProtoMotions · IsaacLab, Newton and MuJoCo in sync',
    'Metatron · 能力合集背景视频': 'Metatron · highlights reel background video',
    'Metatron · 完整展示影片': 'Metatron · full showcase film',
    'Metatron · G1目标身体示意': 'Metatron · G1 target body diagram',
    'Metatron · 风格示例姿态1': 'Metatron · style reference pose 1',
    'Metatron · 风格示例姿态2': 'Metatron · style reference pose 2',
    'Metatron · 风格示例姿态3': 'Metatron · style reference pose 3',
    'Metatron · 密集动作跟踪参考': 'Metatron · dense motion tracking reference',
    'Metatron · 不同座椅场景示意1': 'Metatron · seating example 1',
    'Metatron · 不同座椅场景示意2': 'Metatron · seating example 2',
    'Metatron · 不同座椅场景示意3': 'Metatron · seating example 3',
    '角色控制台：角色、画风、五官与状态': 'Character console · style, facial features and states',
    '7种节日与季节主题展': 'Seven holiday and seasonal themes',
    'Chat stream 对话流': 'Chat stream',
    'Agent roster 智能体名册': 'Agent roster',
    'Character setup 角色设置': 'Character setup',
    'Onboarding 新手引导': 'Onboarding',
    'Desktop companion 桌面伙伴': 'Desktop companion',
    'Progress HUD 进度 HUD': 'Progress HUD',
    'Voice 语音': 'Voice',
    'Refusals and limits 拒绝与限制': 'Refusals and limits',
    'Boot and loading 启动与加载': 'Boot and loading',
    'Celebration 庆祝': 'Celebration',
    '经典版表情总馆（旧版授权）': 'Classic expression gallery (legacy license)',
    'Mood Mates 子站': 'Mood Mates site',
    'Emotion Ball 子站': 'Emotion Ball site',
    'Aora Bot 当前控制台': 'Current Aora Bot console',
    'Aora Bot 官方场景总览': 'Official Aora Bot scene overview',
    'Aora Bot 对话流演示': 'Aora Bot chat stream demo',
    'Aora Bot 节日主题展': 'Aora Bot holiday themes',
    '经典版 Emotion Gallery 表情总馆': 'Classic Emotion Gallery',
    '六个 Aora Bot 角色：球球、草莓、猫、星星、机器人和云宝，在开心、兴奋、害羞、惊讶、好奇、思考、入睡、生气、庆祝与大笑之间不停切换': 'Six Aora Bot characters · Ball, Strawberry, Cat, Star, Robot and Cloud cycle through joy, excitement, shyness, surprise, curiosity, thought, sleep, anger, celebration and laughter',
    '全部 71 个阵容成员排成网格，个个笑着，下方标注成员 id，第一个是球球': 'All 71 smiling characters in a grid with IDs, starting with Ball',
    '7 个主题各一行，每行 6 个主题角色，个个笑着，下方标注角色 id': 'Seven rows of themed characters, each with six smiling faces and their IDs',
    '球球的所有画风：十六种 vector 变体，以及 pixel、kaomoji、ascii 各自的全部变体，同步动起来': 'Ball in every style · 16 vector variations and all pixel, kaomoji and ASCII versions moving in sync',
    'Clawra官方仓库中的参考形象原文件': 'Original Clawra reference portrait on GitHub',
    'Clawra · README 展示图': 'Clawra · README image',
    'Clawra · 自拍一致性参考形象': 'Clawra · reference portrait for consistent selfies',
    'M5Stack StackChan 官方产品与使用说明': 'M5Stack StackChan product and user guide',
    'M5Stack StackChan 官方展示页': 'M5Stack StackChan official showcase',
    'StackChan · 桌面机器人产品预览': 'StackChan · desktop robot preview',
    'StackChan · 硬件与能力总览': 'StackChan · hardware and features',
    'StackChan · 产品重量示意': 'StackChan · product weight',
    'StackChan · 关机操作动图': 'StackChan · powering off',
    'StackChan · 下载模式操作动图': 'StackChan · entering download mode',
    'StackChan · 首次使用界面': 'StackChan · first use',
    'StackChan · 手机App绑定界面': 'StackChan · pairing the mobile app',
    'StackChan · 主页功能总览': 'StackChan · home screen overview',
    'StackChan · 触摸与页面操作动图1': 'StackChan · touch and navigation GIF 1',
    'StackChan · 状态栏说明': 'StackChan · status bar guide',
    'StackChan · 主页按钮说明': 'StackChan · home screen buttons',
    'StackChan · 触摸与页面操作动图2': 'StackChan · touch and navigation GIF 2',
    'StackChan · AI Agent界面': 'StackChan · AI agent screen',
    'StackChan · 表情界面': 'StackChan · expressions',
    'StackChan · Home Assistant与MCP应用': 'StackChan · Home Assistant and MCP apps',
    'StackChan · 手机App界面1': 'StackChan · mobile app screen 1',
    'StackChan · 远程控制界面': 'StackChan · remote control screen',
    'StackChan · 遥控器选择界面': 'StackChan · choosing a controller',
    'StackChan · 应用中心': 'StackChan · app center',
    'StackChan · EzData界面': 'StackChan · EzData screen',
    'StackChan · 舞蹈功能': 'StackChan · dance feature',
    'StackChan · 设置入口': 'StackChan · opening settings',
    'StackChan · 设置界面': 'StackChan · settings screen',
    'StackChan · 手机App界面2': 'StackChan · mobile app screen 2',
    'StackChan · M5Burner固件界面1': 'StackChan · M5Burner firmware screen 1',
    'StackChan · M5Burner固件界面2': 'StackChan · M5Burner firmware screen 2',
    'StackChan · CoreS3用户演示界面': 'StackChan · CoreS3 user demo',
    'StackChan · 官方产品功能演示': 'StackChan · official feature demo',
    'StackChan · 中文使用与语音唤醒演示': 'StackChan · Chinese language and voice activation demo',
    '打开已准备的热点舆情预测示例': 'Explore a public opinion forecast',
    'MiroFish 官方只读示例站': 'MiroFish official read-only demo',
    'Bilibili 官方README链接 · 预测万物：武大舆情群体推演演示': 'Bilibili via README · modeling public opinion at Wuhan University',
    'Bilibili 官方README链接 · 红楼梦前80回：失传结局推演演示': 'Bilibili via README · imagining the lost ending of Dream of the Red Chamber from the first 80 chapters',
    'MiroFish · 武大舆情推演演示封面': 'MiroFish · Wuhan University simulation cover',
    'MiroFish · 红楼梦结局推演演示封面': 'MiroFish · Dream of the Red Chamber simulation cover',
    '预测万物：武大舆情群体推演演示': 'Predict Everything · modeling public opinion at Wuhan University',
    '红楼梦前80回：失传结局推演演示': 'Dream of the Red Chamber · imagining the lost ending from the first 80 chapters',
    '全部官方交互作品': 'All interactive works',
    'Anatomy 官方主展示页': 'Anatomy main showcase',
    'Anatomy 官方交互作品全集': 'Anatomy interactive collection',
    'Anatomy · 可打印交互图纸实物演示': 'Anatomy · physical demo of a printable interactive diagram',
    'AetherViz Master · README 演示总览': 'AetherViz Master · README demo overview',
    '打开官方在线课堂': 'Open the online classroom',
    'TAGI 公开课程体验': 'Try a public TAGI course',
    '官方 README': 'Official README',
    '官方中文 README（总览备选附件也返回 404）': 'Official Chinese README (the alternate overview file also returns 404)',
    '语音管理：Auto、Prompt、Clone 三种模式': 'Voice settings · Auto, Prompt and Clone',
    '3D 交互课件': 'Interactive 3D lesson',
    '交互仿真课件': 'Interactive simulation',
    '游戏式交互课件': 'Game-based lesson',
    '可交互思维导图': 'Interactive mind map',
    '在线编程交互课件': 'Interactive coding lesson',
    'AI 教师操作与引导': 'AI teacher demonstration and guidance',
    '桌面端交互课堂': 'Interactive classroom on desktop',
    '手机端交互课堂': 'Interactive classroom on mobile',
    '平板端交互课堂': 'Interactive classroom on tablet',
    '讲授幻灯片': 'Lecture slides',
    '课堂测验': 'Class quiz',
    '互动课件': 'Interactive course materials',
    '项目式学习 PBL': 'Project-based learning (PBL)',
    '多 Agent 课堂讨论': 'Multi-agent class discussion',
    '从飞书通过 OpenClaw 创建课堂': 'Create a class from Feishu with OpenClaw',
    'Python 教学案例': 'Python lesson example',
    '阿瓦隆游戏课堂案例': 'Avalon game lesson',
    '智谱与 MiniMax 课堂案例': 'Zhipu and MiniMax classroom example',
    'DeepSeek 课堂案例': 'DeepSeek classroom example',
    'OpenMAIC 一站式交互课堂总览': 'OpenMAIC interactive classroom overview',
    '打开 Cowart 网页版': 'Open Cowart in your browser',
    'Cowart 官网': 'Cowart official site',
    'Cowart 官方使用教程': 'Official Cowart tutorial',
    'Cowart 封面': 'Cowart cover',
    '在 Codex 中打开 Cowart 画布': 'Open a Cowart canvas in Codex',
    '使用 Cowart 生成并插入新图': 'Generate and insert an image in Cowart',
    '根据 Cowart 标注截图生成修订图': 'Revise an image from a marked-up Cowart screenshot',
    '编辑 Cowart AI HTML': 'Edit Cowart AI HTML',
    'Cowart AI 影片：从输入创意到在画布中播放成片': 'Cowart AI film · from an idea to playback on the canvas',
    '演示和切换 Cowart AI Slides': 'Present and switch between Cowart AI Slides',
    '官网创作示例：浅绿色方形香水瓶与银灰色金属背景的原创产品摄影': 'Product photo · a square pale green perfume bottle against silver metal',
    '官网创作示例：按标注改成深蓝色玻璃瓶的产品摄影新版本': 'Revised product photo · a dark blue glass bottle made from the annotations',
    '官网创作示例：日光穿过几何楼梯与灰紫色混凝土庭院的原创建筑摄影': 'Architecture photo · sunlight on geometric stairs and a gray-violet concrete courtyard',
    '官网创作示例：抽象 HTML 网页构图：双栏标题与内容、按钮、紫色图形以及代码符号': 'HTML layout · two columns, buttons, purple shapes and code symbols',
    '官网创作示例：深酒红花朵与翡翠色叶片的原创植物微距摄影': 'Macro photo · burgundy flowers and emerald leaves',
    '官网创作示例：银色电车停在雨后蓝色街道上的原创夜景摄影': 'Night photo · a silver tram on a blue street after rain',
    '官网真实标注界面：按箭头和文字修改图片': 'Edit an image with arrows and notes',
    '官网手机端标注界面': 'Annotations on mobile',
    '官网画布生图界面': 'Generate images on the canvas',
    'Image Blaster：从单图到可探索 3D 场景的官方演示动图': 'Image Blaster · from one picture to an explorable 3D scene (official GIF)',
    '作者 GitHub 主页（链接 @sidahuj）': 'Creator’s GitHub profile (links to @sidahuj)',
    '作者 X 原始演示帖': 'Original demo post on X',
    '作者演示：手机拍摄实物后送入 Blender': 'Creator demo · from a phone photo to Blender',
    '官方音效试听库：922 个声音、分类与搜索': 'Sound library · browse or search 922 sounds',
    'Earshot 官方试听站': 'Earshot listening room',
    'Earshot 0.4.0 官方 release': 'Earshot 0.4.0 release',
    '官方 922 音效完整目录': 'Full catalog of 922 sounds',
    'Launch film 声音分析图': 'Launch film · sound analysis',
    'Earshot 1.0 官网发布影片': 'Earshot 1.0 official launch film',
    'Earshot 0.4 发布影片（35 秒）': 'Earshot 0.4 launch film (35 seconds)',
    '从一张照片到拍摄位置：完整定位过程': 'From a photo to its location · the full process',
    '稻田与高架桥案例：原始照片': 'Rice field and viaduct · original photo',
    '沙漠山脊案例：原始照片': 'Desert ridge · original photo',
    '温哥华樱花街道案例：原始照片': 'Vancouver cherry blossoms · original street photo',
    '稻田案例：17 个桥墩间距作为标尺': 'Rice field · measuring distance with 17 bridge spans',
    '稻田案例：前三候选城市天际线叠合': 'Rice field · skyline overlays for the top three cities',
    '稻田案例：拍摄点、视野、铁路与山体证据': 'Rice field · camera position, field of view, railway and mountain clues',
    '稻田案例：铁路桥与候选区域扫描': 'Rice field · scanning rail bridges and candidate areas',
    '稻田案例：桥墩方位射线与铁路线交点': 'Rice field · intersecting sightlines from bridge piers with the railway',
    '沙漠案例：原始沙丘与山脊照片': 'Desert · original dune and ridge photo',
    '沙漠案例：输电线和候选拍摄点扫描': 'Desert · scanning power lines and possible camera positions',
    '沙漠案例：求解相机 1° 横滚前后的天际线误差': 'Desert · skyline error before and after correcting a 1° camera roll',
    '沙漠案例：408 个候选点误差排序': 'Desert · ranking 408 possible locations by error',
    '沙漠案例：最终拍摄位置与视野证据': 'Desert · final camera position and field of view',
    '樱花街道案例：城市树木数据与候选街区': 'Cherry blossoms · city tree records and candidate neighborhoods',
    '樱花街道案例：路灯、车牌、阴影与建筑线索': 'Cherry blossoms · streetlights, license plates, shadows and buildings',
    '樱花街道案例：原照片与 2024/2009 街景对比': 'Cherry blossoms · comparing the photo with street views from 2024 and 2009',
    '樱花街道案例：最终拍摄位置与视野证据': 'Cherry blossoms · final camera position and field of view',
    '长视频与镜头记忆完整展示': 'Long videos and shot memory showcase',
    'Echo-LongVideo 官方 README': 'Echo-LongVideo official README',
    'Echo-WM 官方 README': 'Echo-WM official README',
    'JoyAI-Echo 官方项目入口': 'JoyAI-Echo project site',
    'Echo-WM 官方完整展示页': 'Echo-WM full showcase',
    'Echo-LongVideo 官方完整展示页': 'Echo-LongVideo full showcase',
    'JoyAI-Echo 生成视频概览图': 'JoyAI-Echo generated video overview',
    'Echo-LongVideo 1.5 官方概览图': 'Echo-LongVideo 1.5 official overview',
    '官方 Observatory：默认 Demo Generator': 'Observatory · defaults to Demo Generator',
    '摄像头 + WiFi 双模态融合演示': 'Camera and Wi-Fi sensor fusion demo',
    '3D 点云：无后端时为合成演示': '3D point cloud · synthetic data without a backend',
    'three.js 五种场景演示目录': 'Five three.js scene demos',
    'three.js 01 · 辅助线与点云场景': 'three.js 01 · helpers and point cloud',
    'three.js 02 · 电影镜头与伪 CSI 可视化': 'three.js 02 · cinematic camera and simulated CSI',
    'three.js 03 · GLTF 蒙皮与动画混合': 'three.js 03 · GLTF skinning and animation blending',
    'three.js 04 · FBX 蒙皮（需本地 X Bot.fbx）': 'three.js 04 · FBX skinning (requires a local X Bot.fbx file)',
    'three.js 05 · 摄像头姿态重定向 + CSI（需本地 FBX）': 'three.js 05 · camera pose retargeting and CSI (requires local FBX)',
    '概念动画：WiFi 姿态、呼吸与心率感知': 'Concept animation · Wi-Fi pose, breathing and heart rate sensing',
    '概念图：空间成为 RF 信号': 'Concept art · a space represented by RF signals',
    '架构动画：RuView、Ruflo 与 ruOS 感知工作区': 'Architecture animation · RuView, Ruflo and ruOS sensing workspace',
    '能力说明：存在与运动感知': 'Presence and motion sensing',
    '能力说明：呼吸与生命体征': 'Breathing and vital signs',
    '研究说明：姿态估计及当前限制': 'Pose estimation research and current limitations',
    '架构说明：边缘传感器网格': 'Edge sensor network architecture',
    '能力说明：本地自动化': 'Local automation',
    '工作流说明：AI 操作引导': 'AI-assisted setup',
    '官方演示界面截图：姿态可视化与设置引导': 'Official demo screenshot · pose visualization and setup guide',
    '系统概览与信号处理架构': 'System overview and signal processing architecture',
    '打开官方首页与体验入口': 'Open the official site',
    '仓库声明的官方首页': 'Project website listed on GitHub',
    '官方展示图片': 'Official image',
    '看角色展厅': 'Explore the character gallery',
    '官方演示': 'Official demo',
    '官方页面封面': 'Website cover',
    '打开 Asciify': 'Open Asciify',
    '官方演示视频': 'Official demo video',
    '打开 Graphite': 'Open Graphite',
    'Litecanvas 默认调色板的四种颜色': 'The four colors in the default Litecanvas palette',
    '打开在线编辑器': 'Open the online editor',
    '查看桌面版': 'View the desktop app',
    '看着色器演示': 'Explore shader demos',
    '打开在线编曲台': 'Open the online arranger',
    '了解 Craft': 'Explore Craft',
    '打开在线试验台': 'Open the online REPL',
    '查看 OPENRNDR': 'Explore OPENRNDR',
    '看游戏演示': 'View game demos',
    '打开在线实验室': 'Open the playground',
    '看三维演示': 'View 3D demos',
    '打开网页版': 'Open the web app',
    '长视频 radio 的官方记忆素材清单': 'Official shot memory assets for Radio',
    '世界模型完整视频画廊': 'Full world model video gallery',
    '世界模型 · Echo-WM 官方总览合集': 'World model · official Echo-WM highlights',
    '官方页面演示': 'Website demo',
    '官方展示': 'Official showcase',
    '官方体验': 'Official demo',
    '底层框架补充': 'Underlying framework demo',
    '概念可视化': 'Concept visualization',
    '原理与流程': 'How it works',
    '官方来源提取，播放由来源站提供': 'Official media hosted by the source site',
    '官方演示入口，可在来源页观看': 'Watch the demo on the official site',
    '官方音效样例': 'Official sound sample',
    '作者原帖观看': 'Watch in the creator’s original post',
    '官方演示动图': 'Official animated demo',
    '仓库尚未提供清晰的用途说明。': 'The repository has no clear description yet.',
    '陪伴与互动': 'Companions & interaction',
    '创作工具': 'Creative tools',
    '学习与理解': 'Learning',
    '智能工具': 'AI tools',
    '待判断': 'Uncategorized',
    '创意编程': 'creative coding',
    '动画交互': 'animation and interaction',
    '影像创作': 'visual media',
    '声音创作': 'audio',
    '游戏与三维': 'games and 3D',
    '设计工具': 'design tools',
    '未发现明确的创作或可体验用途': 'no clear creative or hands-on use found',
    '没有明确的可识别许可证': 'no recognizable license found',
    '缺少最近代码更新时间': 'last code update unknown',
    '目标受众相关度不足，需人工判断是否适合独立开发者与创作者。': 'Check whether this project fits independent developers and creators. Audience relevance is low.',
    '尚未提取到可展示的官方图片或视频；封面使用项目名回退。': 'No official images or videos were found. The cover uses the project name.',
    '未确认许可证，先保留候选，使用前请查看仓库授权说明。': 'An unconfirmed license requires manual review. Check the repository license before use.',
    'README 资料不足，尚不能说明如何体验。': 'The README lacks enough detail to explain how to try the project.',
    '近期维护资料不足，需核对实际可用性。': 'Recent maintenance is unclear. Check whether the project still works.',
    '仓库主要是资源集合，缺少可直接体验的独立创作项目。': 'This repository mainly lists resources and lacks a standalone project to try.',
    '仓库已归档，维护可能已停止。': 'This repository is archived and may no longer be maintained.',
    '仓库已归档，不自动收录。': 'Archived repositories are excluded from automatic publication.',
    '模型辅助未完成或返回格式不正确，已回退规则评分；本次未使用模型结果。': 'The model response was incomplete or invalid. Only the rule-based score was used.'
  };

  const hasHan = text => /\p{Script=Han}/u.test(text);
  const label = text => Object.hasOwn(labels, text) ? labels[text] : text;
  function caption(text, fallback) {
    if (!text) return fallback;
    if (!hasHan(text)) return text;
    const result = label(text.trim())
      .replace(/^Metatron 实机 · /, 'Metatron hardware · ')
      .replace(/^StackChan · 官方产品展示 /, 'StackChan · product showcase ')
      .replace(/^StackChan · 官方商店产品图 /, 'StackChan · store photo ')
      .replace(/^MiroFish · 运行截图 /, 'MiroFish · screenshot ')
      .replace(/^首页试听 · /, 'Audio preview · ')
      .replace(/^长视频 /, 'Long video ')
      .replace(/^世界模型 · /, 'World model · ')
      .replace('第一人称 / 世界泛化', 'First person / world generalization')
      .replace('第三人称 / 相机与主体控制', 'Third person / camera and subject control')
      .replace('原生音画与语音', 'Native audio, video and speech')
      .replace('多轮续接 / 视角切换', 'Multi-step generation / viewpoint changes')
      .replace(/^three\.js 官方场景截图 · /, 'three.js scene · ');
    return hasHan(result) ? fallback : result;
  }

  // Keep numeric evidence from backend/scoring.py, including zero counts and missing metadata.
  function reason(text) {
    const match = text.match(/^(.+?) (\d+\/\d+)：(.+)。$/u);
    if (!match) return label(text).replace(/^模型辅助：/, 'AI review · ');
    const [, key, score, detail] = match;
    const count = (value, unit) => value + ' ' + unit + (value === '1' ? '' : 's');
    switch (key) {
      case '受众相关度':
        return 'Audience fit ' + score + ' · ' + detail.split('、').map(label).join(', ');
      case '演示资料':
        return 'Demo materials ' + score + ' · ' + detail.replace(/^(\d+) 项官方媒体，(\d+) 个官方入口$/,
          (_, media, links) => count(media, 'official media item') + ', ' + count(links, 'official link'));
      case '说明完整度':
        return 'Documentation ' + score + ' · ' + detail.replace(/^README (\d+) 字，(有|缺少)使用说明，(有|缺少)示例或功能说明$/,
          (_, size, usage, examples) => 'README with ' + count(size, 'character') +
            (usage === '有' ? ', usage instructions' : ', no usage instructions') +
            (examples === '有' ? ', examples or feature notes' : ', no examples or feature notes'));
      case '维护情况':
        return 'Maintenance ' + score + ' · ' + label(detail).replace(/^(\d+) 天内有代码更新$/,
          (_, days) => days === '0' ? 'code updated on the review date' : 'code updated within ' + count(days, 'day') + ' of review');
      case '许可证':
        return 'License ' + score + ' · ' + label(detail);
      case '社区使用':
        return 'Community ' + score + ' · ' + detail.replace(/^累计 (\d+) Star，仅作为辅助依据$/,
          (_, stars) => count(stars, 'GitHub star') + ' (secondary signal)');
      default:
        return text;
    }
  }

  function restoreGuide(project, guide) {
    const originals = guide.originals || {};
    const untranslated = {};
    for (const [target, key] of [[project, 'watch'], [project, 'steps'], [guide, 'features'], [guide, 'requirements']]) {
      const raw = originals[key] || target[key];
      if (!raw) continue;
      if (Array.isArray(raw)) {
        target[key] = raw.filter(value => !hasHan(value));
        if (target[key].length !== raw.length) untranslated[key] = raw.filter(hasHan);
      } else if (hasHan(raw)) {
        untranslated[key] = raw;
        target[key] = '';
      } else {
        target[key] = raw;
      }
    }
    if (Object.keys(untranslated).length) guide.originals = untranslated;
    else delete guide.originals;
  }

  function localize(project) {
    const guide = project.guide || {};
    const copy = Object.hasOwn(notes, project.id) ? notes[project.id] : null;
    const reviewed = copy && (!copy.repository ||
      (guide.mode === 'edited' && guide.reviewedAt === (copy.reviewedAt || '2026-12-12') &&
       project.repo?.toLowerCase() === 'https://github.com/' + copy.repository.toLowerCase()));
    project.searchZh ??= [project.subtitle, project.tags, project.overview, project.watch, project.steps,
      project.learn, guide.features, guide.requirements].flat().filter(Boolean).join(' ');
    if (reviewed) {
      const {repository, reviewedAt, features, requirements, ...fields} = copy;
      if (project.guide) {
        guide.features = [...(features || [])];
        guide.requirements = [...(requirements || [])];
      }
      Object.assign(project, fields, {steps: [...copy.steps]});
    } else {
      const source = project.subtitleOriginal || project.subtitle;
      project.subtitle = caption(source, 'No English description is available yet. See the repository for details.');
      if (source === project.subtitle || source === '仓库尚未提供清晰的用途说明。') delete project.subtitleOriginal;
      else project.subtitleOriginal = source;
      if (project.localization?.language !== 'en') restoreGuide(project, guide);
      if (hasHan(project.learn)) project.learn = '';
    }
    // Only the first discovery tag is a site label. The rest are upstream topic IDs.
    if (project.tags?.length && !copy?.tags) project.tags = [label(project.tags[0]), ...project.tags.slice(1)];
    if (guide.entry) guide.entry.title = caption(guide.entry.title, 'Open project');
    for (const source of project.sources || []) source.title = caption(source.title, 'Project source');
    for (const demo of project.liveDemos || []) {
      demo.title = caption(demo.titleOriginal || demo.title, 'Open demo');
      delete demo.titleOriginal;
    }
    for (const item of project.media || []) {
      item.searchZh ??= [item.title, item.displayNote].filter(Boolean).join(' ');
      const source = item.titleOriginal || item.title;
      item.title = caption(source, 'Official media');
      if (item.title === 'Official media' && source !== item.title) item.titleOriginal = source;
      else delete item.titleOriginal;
      if (item.displayNote) item.displayNote = label(item.displayNote);
    }
    const evaluation = project.evaluation;
    if (evaluation?.reasons) evaluation.reasons = evaluation.reasons.map(reason);
    if (evaluation?.weaknesses) evaluation.weaknesses = evaluation.weaknesses.map(reason);
    project.localization = {language: 'en', subtitle: reviewed ? 'edited' : 'native', pending: 0};
  }

  // Keep upstream identifiers and original captions searchable across languages.
  function applyEdition(project, edition, translate) {
    const note = edition.projects?.[project.id];
    const matches = note && note.repo.toLowerCase() === project.repo?.toLowerCase() &&
      (!note.revision || note.revision === (project.guide?.readmeSha256 || project.guide?.reviewedAt));
    const guide = project.guide;
    if (matches) {
      const original = project.subtitleOriginal || project.subtitle;
      if (original && !original.startsWith('No English description')) project.subtitleOriginal = original;
      project.subtitle = note.subtitle;
      project.tags = [note.tag, ...project.tags.slice(1).map(tag => translate(tag))];
      if (guide) {
        guide.originals = guide.originals || {watch:project.watch, steps:project.steps,
          features:guide.features, requirements:guide.requirements};
        guide.features = [];
        guide.requirements = [];
        guide.mode = 'editorial';
      }
      project.steps = note.steps;
      project.watch = note.watch;
      project.overview = note.overview || '';
      project.learn = '';
      project.boundary = '';
      project.mediaIntro = '';
    } else if (project.subtitle?.startsWith('No English description')) {
      project.subtitle = translate('fallback');
    }
    for (const item of [...(project.sources || []), ...(project.liveDemos || []), ...project.media, guide?.entry]) {
      if (item?.title) item.title = translate(item.title);
      if (item?.displayNote) item.displayNote = translate(item.displayNote);
    }
    if (project.evaluation?.reasons) {
      const formats = [
        [/^(\d+) official media items?$/, 'mediaEvidence'],
        [/^(\d+) official links?$/, 'linkEvidence'],
        [/^README with (\d+) characters?$/, 'docEvidence'],
        [/^(\d+) GitHub stars? \(secondary signal\)$/, 'starEvidence'],
        [/^code updated within (\d+) days? of review$/, 'dayEvidence']
      ];
      function evidence(text) {
        for (const [pattern,key] of formats) {
          const match = text.match(pattern);
          if (match) return translate(key,text,match[1]);
        }
        return translate(text);
      }
      project.evaluation.reasons = project.evaluation.reasons.map(reason => {
        const match = reason.match(/^(.+?) (\d+\/\d+) · (.+)$/);
        if (!match) return translate(reason);
        const [,key,score,detail] = match;
        return translate(key === 'Documentation' ? 'Documentation quality' : key) + ' ' + score +
          ' · ' + detail.split(', ').map(evidence).join(translate(', '));
      });
    }
    project.localization.language = edition.tag;
  }

  window.ATLAS_LOCALIZE_PROJECTS = projects => {
    const {locale,translate} = window.ATLAS_I18N || {};
    for (const project of projects) {
      if (locale?.messages && project.localization?.language === locale.tag) continue;
      localize(project);
      if (locale?.messages) applyEdition(project, locale, translate);
    }
    return projects;
  };
  window.ATLAS_PROJECT_EN = window.ATLAS_LOCALIZE_PROJECTS;
})();
