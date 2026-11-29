import { uid, dateKey, addDays, generatePath, schedule, scoreQuiz, lessons } from './domain.js';
const question = (id, topic, prompt, options, answer, explanation, type = 'MCQ') => ({ id, topic, prompt, options, answer, explanation, type });
export const banks = {
  javascript: [
    question('js1', 'Variables', 'Which declaration creates a block-scoped variable that can be reassigned?', ['const', 'let', 'var', 'static'], 1, 'let is block-scoped and allows reassignment. const is also block-scoped, but its binding cannot be reassigned.'),
    question('js2', 'Variables', 'A const object can have its properties changed.', ['True', 'False'], 0, 'const prevents rebinding the variable. It does not freeze the object or its properties.', 'True / False'),
    question('js3', 'Functions', 'What does a function return if it has no return statement?', ['null', 'false', 'undefined', '0'], 2, 'A JavaScript function without an explicit return statement returns undefined.'),
    question('js4', 'Functions', 'Which expression defines an arrow function that doubles a number?', ['x => x * 2', 'x -> x * 2', 'function => x * 2', '(x) = x * 2'], 0, 'An arrow function uses =>. With an expression body, the expression is returned implicitly.'),
    question('js5', 'Arrays', 'Which array method creates a new array by transforming every element?', ['forEach()', 'push()', 'map()', 'find()'], 2, 'map() returns a new array containing the result of applying a function to each element.'),
    question('js6', 'Arrays', 'Array.filter() changes the original array.', ['True', 'False'], 1, 'filter() creates a new array containing the elements that pass its test. It does not mutate the original.', 'True / False'),
    question('js7', 'DOM', 'Which method selects the first element matching a CSS selector?', ['document.find()', 'document.querySelector()', 'document.getAll()', 'document.selectFirst()'], 1, 'querySelector() returns the first matching element, or null if there is no match.'),
    question('js8', 'DOM', 'Which event is most appropriate for responding to text changes in an input?', ['load', 'scroll', 'input', 'mouseover'], 2, 'The input event fires when a user changes an input value, including typing, pasting, and deleting.')
  ],
  design: [
    question('ux1', 'Accessibility', 'What is the minimum WCAG AA contrast ratio for normal-size text?', ['2:1', '3:1', '4.5:1', '7:1'], 2, 'WCAG AA requires at least 4.5:1 for normal text. Large text requires at least 3:1.'),
    question('ux2', 'Accessibility', 'Color alone is sufficient to communicate an error.', ['True', 'False'], 1, 'Add text, an icon, or another visual indicator so that errors can be understood without relying on color.', 'True / False'),
    question('ux3', 'Research', 'What is the main purpose of a usability test?', ['Validate the designer’s taste', 'Observe how people use a design', 'Choose a brand color', 'Count page visits'], 1, 'Usability testing observes representative users completing tasks to identify friction and understand behavior.'),
    question('ux4', 'Research', 'A leading interview question can bias the answer.', ['True', 'False'], 0, 'Leading questions imply an expected answer. Open, neutral questions produce more reliable evidence.', 'True / False'),
    question('ux5', 'Hierarchy', 'Which change most directly establishes a clear primary action?', ['Make every button bright', 'Remove all whitespace', 'Give one action visual emphasis', 'Add more animations'], 2, 'A clear primary action uses consistent visual emphasis and allows supporting actions to remain subordinate.'),
    question('ux6', 'Hierarchy', 'Whitespace can help show which elements belong together.', ['True', 'False'], 0, 'Proximity and whitespace create groups and help readers understand relationships between elements.', 'True / False')
  ],
  python: [
    question('py1', 'Types', 'Which Python type represents an ordered, mutable collection?', ['tuple', 'list', 'set', 'bool'], 1, 'A list is ordered and mutable. Tuples are ordered but immutable.'),
    question('py2', 'Types', 'Python dictionaries store key-value pairs.', ['True', 'False'], 0, 'Dictionaries map unique, hashable keys to values.', 'True / False'),
    question('py3', 'Functions', 'Which keyword defines a function in Python?', ['func', 'function', 'def', 'let'], 2, 'Python uses def, followed by a function name, parentheses, and a colon.'),
    question('py4', 'Functions', 'A Python function can return more than one value using a tuple.', ['True', 'False'], 0, 'Comma-separated return values are packed into a tuple, which a caller can unpack.', 'True / False'),
    question('py5', 'Control flow', 'What does range(3) produce when iterated?', ['1, 2, 3', '0, 1, 2', '0, 1, 2, 3', '3'], 1, 'range(3) starts at zero and stops before three, producing 0, 1, 2.'),
    question('py6', 'Control flow', 'Indentation defines blocks in Python.', ['True', 'False'], 0, 'Python uses indentation to group statements into blocks, such as the body of a loop or function.', 'True / False')
  ],
  general: [
    question('g1', 'Recall', 'Which technique is an example of active recall?', ['Rereading a chapter', 'Answering a question from memory', 'Highlighting every sentence', 'Copying a paragraph'], 1, 'Retrieving an answer from memory practices recall. Checking the answer afterward gives useful feedback.'),
    question('g2', 'Recall', 'Testing yourself can reveal gaps in your understanding.', ['True', 'False'], 0, 'A self-test helps identify what you can retrieve and what needs more attention.', 'True / False'),
    question('g3', 'Practice', 'What is the most useful next step after a practice mistake?', ['Ignore it', 'Stop studying the topic', 'Review the cause and try a related problem', 'Memorize only the answer'], 2, 'Understanding the reason for an error and applying the correction supports more transferable learning.'),
    question('g4', 'Practice', 'Spacing practice across several days can support long-term retention.', ['True', 'False'], 0, 'Distributed practice gives you repeated opportunities to retrieve and strengthen knowledge over time.', 'True / False')
  ]
};
banks.javascript.push(
  question('js9','Functions','What does lexical scope mean?',['Scope is based on where code is written','Scope changes with the caller','Every variable is global','Only functions can access variables'],0,'Lexical scope is determined by the location of declarations in the source code. Inner scopes can access bindings in enclosing scopes.'),
  question('js10','Variables','What is the result of typeof null?',['"null"','"undefined"','"object"','"boolean"'],2,'typeof null returns "object", a long-standing JavaScript quirk. Use value === null to check for null.')
);
banks.javascript.push(
  question('js11','Variables','Which operator compares both type and value?',['==','===','=','!='],1,'Strict equality (===) compares operands without performing type coercion.'),
  question('js12','Variables','What does an uninitialized let variable contain after its declaration?',['0','null','undefined','false'],2,'After a let declaration without an initializer, the value is undefined.'),
  question('js13','Functions','Which statement about a closure is correct?',['It remembers access to its lexical environment','It copies every global variable','It prevents every memory leak','It only works with arrow functions'],0,'A closure is a function together with access to the lexical environment in which it was created.'),
  question('js14','Functions','Default parameters are used when an argument is undefined.', ['True','False'],0,'A default parameter is applied when the argument is omitted or explicitly undefined, but not when it is null.','True / False'),
  question('js15','Arrays','Which method finds the first value that passes a test?',['filter()','map()','find()','sort()'],2,'find() returns the first matching value, or undefined if nothing matches.'),
  question('js16','Arrays','What is the first index of a JavaScript array?',['0','1','-1','The array length'],0,'JavaScript arrays use zero-based indexing, so the first element has index 0.'),
  question('js17','DOM','Which property safely displays a string as text in an element?',['innerHTML','textContent','outerHTML','documentHTML'],1,'textContent treats the value as text instead of parsing it as HTML.'),
  question('js18','DOM','A semantic button can be activated from the keyboard without custom keyboard handlers.',['True','False'],0,'Native buttons support keyboard activation and expose their role to assistive technology.','True / False'),
  question('js19','Variables','What is the result of Boolean(0)?',['true','false','undefined','null'],1,'Zero is falsy, so converting it with Boolean produces false.'),
  question('js20','Functions','An inner function can access variables from an enclosing function.',['True','False'],0,'Lexical scope allows an inner function to access bindings declared in its enclosing environment.','True / False'),
  question('js21','Arrays','Which operation adds an element to the end of an array and mutates it?',['map()','filter()','push()','slice()'],2,'push() appends elements to the existing array and returns its new length.'),
  question('js22','DOM','What should code expect if querySelector finds no matching element?',['An empty array','false','null','An exception every time'],2,'querySelector returns null when no element matches. Check the result before accessing its properties.')
);
banks.design.push(
  question('ux7','Accessibility','What helps a keyboard user see where they are on a page?',['A visible focus indicator','A decorative animation','A gradient background','An extra font'],0,'A clear focus indicator shows which control will receive the next keyboard action.'),
  question('ux8','Research','Which interview question is most neutral?',['Wouldn’t a calendar be helpful?','Do you love our new planner?','Tell me about the last time you planned a study session.','Isn’t this design easier?'],2,'Asking about a specific past experience avoids implying an expected answer.'),
  question('ux9','Hierarchy','Making every control visually prominent strengthens hierarchy.',['True','False'],1,'If everything competes for attention, it becomes harder to identify a primary action.','True / False'),
  question('ux10','Accessibility','Which element is the best starting point for an action that submits a form?',['A styled div','A button','A paragraph','An image without text'],1,'A native button provides semantics, keyboard behavior, and support for form submission.'),
  question('ux11','Research','A usability test task should describe a goal rather than name the control to click.',['True','False'],0,'Goal-based tasks reveal whether participants can discover and understand the interface.','True / False'),
  question('ux12','Hierarchy','Which principle groups nearby elements as related?',['Proximity','Motion blur','Perspective','Saturation'],0,'The principle of proximity suggests that elements placed close together are perceived as a group.')
);
banks.python.push(
  question('py7','Types','Which collection is immutable?',['list','dict','tuple','set'],2,'A tuple cannot have its elements reassigned after creation.'),
  question('py8','Functions','What does a function with no explicit return produce?',['0','None','False','An empty string'],1,'Python functions return None when they finish without returning an explicit value.'),
  question('py9','Control flow','Which keyword exits the nearest loop?',['returnall','skip','break','exitloop'],2,'break exits the nearest enclosing for or while loop.'),
  question('py10','Types','A dictionary key must be hashable.',['True','False'],0,'Hashable keys allow a dictionary to locate values. Mutable lists cannot be dictionary keys.','True / False'),
  question('py11','Functions','What does a parameter represent?',['A named input in a function definition','A file extension','A loop counter only','An error code'],0,'A parameter names an input in a function definition; an argument is the value supplied by a call.'),
  question('py12','Control flow','range(1, 4) includes 4.',['True','False'],1,'The stop value is excluded. range(1, 4) produces 1, 2, and 3.','True / False')
);
const notesLibrary = {
  Variables: {
    summary: 'Variables give a name to values so that a program can remember and work with information. In modern JavaScript, use const when a binding will stay the same and let when you need to reassign it. Both declarations are block-scoped, so they are available inside the block in which they are declared. A value has a type, such as string, number, boolean, undefined, or object. JavaScript infers that type from the value rather than requiring a declaration. Remember that const protects the binding, not an object’s contents. Try predicting a small program’s output before running it, then explain any difference between your prediction and the result.',
    concepts: [['Binding','A named connection to a value, created by a variable declaration.'],['Block scope','The region inside a pair of braces in which let and const bindings are available.'],['Primitive value','A basic immutable value such as a string, number, or boolean.']],
    takeaways: ['Prefer const unless you need to reassign the binding.','A variable name should describe what its value means.','const does not make an object immutable.'],
    revision: '## Choose a declaration\n- Use **const** for bindings that stay the same.\n- Use **let** when reassignment is necessary.\n\n## Check your understanding\nExplain the difference between changing an object and rebinding a variable.',
    tasks: ['Declare a name, an age, and a boolean using const.','Use let to count three completed study sessions.']
  },
  Functions: {
    summary: 'A function packages a small piece of behavior into a reusable unit. Inputs arrive as parameters, and a return statement sends a result to the caller. Keep a function focused on one job and choose a name that describes its action. JavaScript supports function declarations, function expressions, and arrow functions. An arrow function with an expression body returns that expression implicitly. Scope determines which variables a function can access; inner functions can use bindings in their surrounding lexical environment. Practice by writing a function, calling it with several inputs, and checking its return value. Include an edge case so that you understand the behavior beyond a single example.',
    concepts: [['Parameter','A named input declared in a function definition.'],['Return value','The result passed back to the caller by a return statement.'],['Lexical scope','Variable access determined by where code is written in the source.']],
    takeaways: ['Give each function one clear responsibility.','A function without an explicit return returns undefined.','Expression-body arrow functions return their expression.'],
    revision: '## Functions & scope\nA function connects **inputs**, behavior, and an output.\n- Name parameters clearly.\n- Return a result rather than relying on a global variable.\n- Test ordinary inputs and an edge case.\n\n## Recall prompt\nHow does lexical scope differ from the order in which functions are called?',
    tasks: ['Write a function that converts minutes into seconds.','Write an arrow function that doubles a number.','Test a function with zero and a negative number.']
  },
  Arrays: {
    summary: 'An array stores an ordered collection of values. Its indexes start at zero, and its length tells you how many elements it contains. Choose an array method based on your goal: map transforms each element, filter selects elements that pass a test, and find returns the first matching element. These methods make data transformations easier to read when their callbacks stay small. Some operations, including push and splice, mutate the original array; map and filter create new arrays. Before choosing a method, decide whether the original collection should change. Practice with a list of lessons, using filter to select incomplete lessons and map to extract their titles.',
    concepts: [['Index','A zero-based position in an ordered array.'],['Callback','A function passed to another function to perform an operation.'],['Mutation','A change made directly to an existing value or collection.']],
    takeaways: ['The first array element has index zero.','map transforms; filter selects; find returns one match.','Know whether your chosen method mutates its input.'],
    revision: '## Array method guide\n- **map**: one transformed result per element.\n- **filter**: elements that pass a test.\n- **find**: the first matching element.\n\nAsk yourself whether you need a new array or a single value.',
    tasks: ['Filter an array of lessons to keep incomplete ones.','Map a list of objects into a list of titles.']
  },
  DOM: {
    summary: 'The document object model represents a web page as a tree of nodes. JavaScript can select elements, read their properties, and respond to user events. Use querySelector to find the first element matching a CSS selector, and check for null before working with a result that may be absent. An event listener connects a user action to a function. For text fields, the input event responds when the value changes. Keep rendering and application data clearly connected so that the interface reflects the current state. When displaying untrusted text, prefer textContent to inserting raw HTML. Test interactions with both a pointer and a keyboard to make sure controls remain usable.',
    concepts: [['DOM node','An object representing part of a document, such as an element or text.'],['Selector','A CSS pattern used to locate an element in the document.'],['Event listener','A function registered to respond to an event on a target.']],
    takeaways: ['querySelector can return null.','Use semantic buttons for interactive actions.','Render untrusted text safely.'],
    revision: '## Select, listen, update\n1. Select the element.\n2. Register an event listener.\n3. Update application data.\n4. Reflect the data in the interface.\n\nUse **textContent** for untrusted text.',
    tasks: ['Build a button that counts clicks.','Filter a lesson list when a search input changes.']
  },
  Hierarchy: {
    summary: 'Visual hierarchy helps a reader understand what matters first and how the rest of a page relates to it. Establish a clear primary heading, use a consistent type scale, and group related information with space. Emphasis should serve a purpose: when every element is prominent, the reader has no useful starting point. A primary action should stand out while supporting actions remain easy to discover. Alignment creates order and makes a composition feel intentional. Test a layout by stepping back and describing its reading order. If the intended action is difficult to find, simplify the competing elements before adding more color, icons, or decoration.',
    concepts: [['Hierarchy','A visual ordering that communicates relative importance.'],['Proximity','Grouping related elements by placing them near each other.'],['Alignment','Positioning elements along shared edges or axes.']],
    takeaways: ['Establish one clear primary action.','Use whitespace to communicate relationships.','A consistent type scale strengthens reading order.'],
    revision: '## A hierarchy check\n- What do you see first?\n- What can you do next?\n- Which items belong together?\n\nUse **size**, weight, alignment, and space to answer these questions.',
    tasks: ['Sketch a page with one primary action.','Improve the spacing and reading order of a crowded form.']
  },
  Accessibility: {
    summary: 'Accessible interfaces help people use a product across different abilities, devices, and contexts. Begin with semantic HTML, visible labels, and controls that work with a keyboard. Normal text needs a contrast ratio of at least 4.5 to 1 to meet WCAG AA; large text needs at least 3 to 1. Never rely on color alone to explain an error or a status. Add descriptive text and make focus clearly visible. Motion should respect a user’s reduced-motion preference. Accessibility is easier to build into a design than to add at the end. Test the actual task flow, including validation and recovery, rather than checking only a static screen.',
    concepts: [['Contrast ratio','A measurement of the difference in luminance between foreground and background.'],['Semantic HTML','Elements that describe the purpose and structure of their content.'],['Keyboard focus','The control that currently receives keyboard interaction.']],
    takeaways: ['Normal text needs at least 4.5:1 contrast for WCAG AA.','Every form control needs an accessible name.','Use text alongside color for statuses and errors.'],
    revision: '## Test the essentials\n- Navigate with **Tab** and activate with Enter or Space.\n- Check labels, headings, and error messages.\n- Confirm visible focus.\n- Respect reduced motion.',
    tasks: ['Complete a form using only the keyboard.','Check a text and background color pair for contrast.']
  },
  Research: {
    summary: 'User research helps a team understand people’s goals, contexts, and difficulties before choosing a solution. Start with a clear research question and choose a method that can provide evidence for it. Interviews explore experiences and motivations, while usability tests reveal how people attempt tasks with a product. Ask open, neutral questions and avoid implying the answer you expect. During a test, observe behavior and invite the participant to think aloud without steering them toward a control. Separate what you observed from your interpretation. Look for patterns across participants and use those findings to decide what to improve and what to investigate next.',
    concepts: [['Research question','The specific uncertainty that a study aims to resolve.'],['Usability test','Observation of representative users attempting realistic tasks.'],['Leading question','A question that suggests an expected answer and can bias a response.']],
    takeaways: ['Choose a method to match your research question.','Ask neutral questions about real experiences.','Distinguish observations from interpretations.'],
    revision: '## Before a session\nDefine a question and a realistic task.\n## During a session\nObserve, listen, and avoid leading.\n## After a session\nGroup evidence and identify actionable patterns.',
    tasks: ['Write three neutral interview questions.','Create a usability task without naming the control to use.']
  },
  Types: {
    summary: 'Python represents different kinds of information with different types. Strings store text, integers represent whole numbers, and booleans represent true or false conditions. Lists are ordered, mutable collections, while tuples are ordered and immutable. A dictionary connects unique keys to values, making it useful for structured records such as a lesson with a title and duration. Choose a type based on the operations you need to perform. Use type to inspect a value while exploring, and read error messages when an operation is unsupported. Practice by modeling a small collection of study tasks and explaining why each field uses its chosen type.',
    concepts: [['List','An ordered, mutable Python collection.'],['Dictionary','A mapping from unique, hashable keys to values.'],['Type','A category that determines the values and operations an object supports.']],
    takeaways: ['Lists can be changed after creation.','Dictionaries hold key-value pairs.','Choose data structures to match your operations.'],
    revision: '## Core Python types\n- **str**: text\n- **int**: whole numbers\n- **bool**: true or false\n- **list**: ordered and mutable\n- **dict**: key-value pairs',
    tasks: ['Create a dictionary describing a lesson.','Store three lesson dictionaries in a list.']
  },
  'Control flow': {
    summary: 'Control flow determines which statements a Python program executes and how often it executes them. An if statement chooses behavior based on a condition, and a for loop processes the items in an iterable. Python uses indentation to define the body of each block, so consistent spacing is part of the language’s syntax. The range function produces a sequence of numbers; range of three yields zero, one, and two. Break a problem into small decisions and repeated steps before writing code. Trace the values through a short example and check boundary cases, such as an empty collection or a condition that is false.',
    concepts: [['Condition','An expression evaluated to decide which branch should run.'],['Iteration','Repeating an operation for items in a sequence or while a condition holds.'],['Indentation','Leading whitespace that defines Python statement blocks.']],
    takeaways: ['Indentation defines blocks in Python.','range stops before its upper bound.','Trace loops with small examples before scaling up.'],
    revision: '## Think in steps\n- Use **if** to choose.\n- Use **for** to repeat over items.\n- Check indentation.\n- Test the empty and boundary cases.',
    tasks: ['Print the numbers from zero to four.','Count completed lessons in a list.']
  }
};
notesLibrary.Recall = notesLibrary.Practice = {
  summary: 'Effective study connects understanding, retrieval, and application. Begin by identifying what you want to be able to explain or do at the end of a session. Work through a clear example, then close the resource and try to recall the main ideas in your own words. Use a small practice task to reveal gaps in your understanding. Review the reason behind an error instead of memorizing only its answer. Returning to a topic across several days gives you repeated opportunities to retrieve it. Keep a short record of what became clearer and what still needs attention, then use that evidence to plan your next study session.',
  concepts: [['Active recall','Retrieving information from memory instead of only rereading it.'],['Spaced practice','Distributing study over multiple sessions separated in time.'],['Feedback','Information that helps identify a gap and improve a future attempt.']],
  takeaways: ['Set an observable objective for a study session.','Test recall before checking a resource.','Use mistakes to choose the next practice task.'],
  revision: '## A focused study loop\n1. Set an objective.\n2. Learn through an example.\n3. Recall without looking.\n4. Practise and check.\n5. Return to the topic later.',
  tasks: ['Explain the topic without checking your notes.','Write a question that would reveal a misunderstanding.']
};
const pythonFunctionNotes = {
  summary: 'A Python function packages a specific behavior into a reusable unit. Define a function with the def keyword, name its inputs as parameters, and indent the statements that form its body. A return statement sends a result back to the caller; without one, the function returns None. Choose a clear name that describes the work and keep each function focused on one responsibility. Python can return a tuple of values, which the caller can unpack into separate variables. Practice by writing a short function, calling it with different arguments, and inspecting the output. Include a boundary case so that you understand how it behaves beyond a single example.',
  concepts: [['Parameter','A named input in a Python function definition.'],['Return value','A result sent to the caller, or None when no explicit value is returned.'],['Tuple unpacking','Assigning the elements of an ordered collection to separate names.']],
  takeaways: ['Define Python functions with def and an indented body.','A function without an explicit return returns None.','Multiple return values can be packed into a tuple.'],
  revision: '## Define a function\nUse **def**, a descriptive name, and an indented body.\n## Return a result\n- Use return to pass a result to the caller.\n- No explicit return produces None.\n- A tuple can carry several results.',
  tasks: ['Write a function that converts minutes to seconds.','Return the smallest and largest values from a list as a tuple.']
};
export function sampleNotes(lesson, lowerConfidence = false) {
  let base = notesLibrary[lesson.topicIds[0]] || notesLibrary.Practice;
  if(lesson.sampleSubject==='python' && lesson.topicIds[0]==='Functions') base = pythonFunctionNotes;
  return { summary:base.summary,keyConcepts:base.concepts.map(([term,definition])=>({term,definition,topicId:lesson.topicIds[0]})),takeaways:[...base.takeaways],revisionNotes:base.revision,practiceTasks:[...base.tasks],source:'sample',generatedAt:new Date().toISOString(),editedAt:null,lowerConfidence };
}
export function createSeed() {
  const today=dateKey();
  const state={version:3,settings:{name:'Alex',dailyGoal:30,weeklyHours:5,level:'Beginner',showPracticeTasks:true,availability:{0:0,1:60,2:60,3:60,4:60,5:60,6:45}},courses:[],sessions:[],history:[],attempts:[],plan:[],revisions:[],timer:null,quizDraft:null,wizardDraft:null,planner:{startDate:today,deadline:addDays(today,42),courseId:'all',availability:{0:0,1:60,2:60,3:60,4:60,5:60,6:45}}};
  const specs=[
    {title:'JavaScript Essentials',subject:'Web development',difficulty:'Beginner',description:'From your first variable to your first interactive experience. Build a practical foundation in the language of the web.',color:'sage',completed:5,video:'https://www.youtube.com/watch?v=W6NZfCO5SIk',prerequisites:['Basic HTML & CSS','Comfort with a code editor'],goal:{objective:'Build interactive websites with confidence',level:'Beginner',knownTopics:'',weeklyHours:5,targetDate:addDays(today,28)}},
    {title:'The Art of UI Design',subject:'Design',difficulty:'Intermediate',description:'Develop your eye for thoughtful interfaces. Explore visual hierarchy, understand your users, and turn ideas into experiences.',color:'lavender',completed:2,video:'',prerequisites:['Curiosity about digital products'],goal:{objective:'Design clear, accessible digital products',level:'Intermediate',knownTopics:'',weeklyHours:3,targetDate:addDays(today,42)}},
    {title:'Python, from the Ground Up',subject:'Python',difficulty:'Beginner',description:'Learn to think in Python. Discover the fundamentals through approachable examples and small, useful projects.',color:'peach',completed:0,video:'https://www.youtube.com/watch?v=rfscVS0vtbw',prerequisites:['Basic computer literacy'],goal:{objective:'Automate everyday tasks with Python',level:'Beginner',knownTopics:'',weeklyHours:3,targetDate:addDays(today,60)}}
  ];
  for(const {completed,...spec} of specs){
    const c={...spec,id:uid(),createdAt:today,sample:true,modules:[]}; c.modules=generatePath(c);
    lessons(c).forEach((l,i)=>{l.notes=sampleNotes(l);l.transcript=`Sample transcript excerpt — ${l.title}. ${l.notes.summary}`;if(i<completed){l.status='completed';l.completedAt=addDays(today,-(completed-i));}});
    state.courses.push(c);
  }
  [18,42,35,25].forEach((minutes,i)=>state.sessions.push({id:uid(),date:addDays(today,-i),minutes,courseId:state.courses[0].id,lessonId:lessons(state.courses[0])[Math.min(i,4)].id,title:'JavaScript practice',source:'sample'}));
  state.history=state.courses.flatMap(c=>lessons(c).filter(l=>l.status==='completed').map(l=>({id:uid(),type:'lesson',date:l.completedAt,timestamp:`${l.completedAt}T12:00:00`,title:l.title,courseId:c.id}))).sort((a,b)=>b.date.localeCompare(a.date));
  const c=state.courses[0];
  [3,1].forEach((days,i)=>{const qs=banks.javascript.slice(0,10); const answers=Object.fromEntries(qs.map((q,n)=>[q.id,n<(i?7:5)?q.answer:(q.answer+1)%q.options.length])); const result=scoreQuiz(qs,answers);state.attempts.push({...result,answers,id:uid(),courseId:c.id,quizId:`${c.id}-adaptive`,title:'JavaScript · Mixed practice',difficulty:1,completedAt:`${addDays(today,-days)}T12:00:00`,sample:true});});
  state.plan=schedule(state).tasks;
  return state;
}
