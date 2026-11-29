"""Build the repository-reviewed hackathon pitch with genuine demo screenshots."""
from pathlib import Path
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
from pptx.enum.text import MSO_ANCHOR

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent
prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333333), Inches(7.5)
INK, PAPER, MINT = '173C38', 'F7F5EF', 'C9E7CE'
FONT = 'Arial'

def box(s, x, y, w, h, color, radius=False):
    sh = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    sh.fill.solid(); sh.fill.fore_color.rgb = RGBColor.from_string(color)
    sh.line.fill.background()
    if radius:
        sh.adjustments[0] = .07
    return sh

def text(s, content, x, y, w, h, size=24, color=INK, bold=False):
    sh = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = sh.text_frame; tf.clear(); tf.word_wrap = True
    tf.margin_left = tf.margin_right = Inches(.01)
    tf.margin_top = tf.margin_bottom = 0
    for i, line in enumerate(content.split('\n')):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.text = line; p.font.name = FONT; p.font.size = Pt(size)
        p.font.bold = bold; p.font.color.rgb = RGBColor.from_string(color)
        p.space_after = Pt(5)
    return sh

def line(s,x1,y1,x2,y2,color=MINT,width=2):
    sh=s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    sh.line.color.rgb=RGBColor.from_string(color); sh.line.width=Pt(width)

def base(n, criterion, dark=False):
    s=prs.slides.add_slide(prs.slide_layouts[6]); s.background.fill.solid()
    s.background.fill.fore_color.rgb=RGBColor.from_string(INK if dark else PAPER)
    fg=PAPER if dark else INK
    text(s,'LECLY',.55,.32,2,.25,12,fg,True)
    text(s,criterion.upper(),8.0,.32,4.75,.26,11,fg)
    line(s,.55,.82,12.78,.82,MINT if dark else INK,.7)
    text(s,'Tocken maxers  /  Hackathon 2026',.55,7.12,9,.18,10,fg)
    text(s,f'{n:02}',12.3,7.08,.5,.25,12,fg)
    return s

def notes(s,pitch,sources):
    s.notes_slide.notes_text_frame.text=pitch+'\n\nEvidence: '+sources

def image_contain(s, filename, x,y,w,h):
    from PIL import Image
    iw,ih=Image.open(OUT/filename).size
    scale=min(w/iw,h/ih); dw,dh=iw*scale,ih*scale
    s.shapes.add_picture(str(OUT/filename),Inches(x+(w-dw)/2),Inches(y+(h-dh)/2),width=Inches(dw),height=Inches(dh))

def image_region(s, filename, bounds, x,y,w,h):
    """PowerPoint crop only; the original screenshot stays embedded in the deck."""
    from PIL import Image
    iw,ih=Image.open(OUT/filename).size
    l,t,r,b=bounds; scale=min(w/(r-l),h/(b-t)); dw,dh=(r-l)*scale,(b-t)*scale
    sh=s.shapes.add_picture(str(OUT/filename),Inches(x+(w-dw)/2),Inches(y+(h-dh)/2),width=Inches(dw),height=Inches(dh))
    sh.crop_left=l/iw; sh.crop_top=t/ih; sh.crop_right=1-r/iw; sh.crop_bottom=1-b/ih

# 1. The surprising idea is the opening claim, not a late feature list.
s=base(1,'Wow factor',True)
text(s,'Lecly',.65,1.15,8,1.15,76,PAPER,True)
text(s,'Every study question can\nimprove the next lecture.',.65,2.65,11.9,1.65,43,PAPER,True)
box(s,.65,5.08,12.0,1.18,MINT,True)
text(s,'Course materials',.95,5.47,3.1,.45,24,INK,True)
text(s,'→',4.0,5.4,.5,.5,30)
text(s,'Student practice',4.7,5.47,3.3,.45,24,INK,True)
text(s,'→',8.03,5.4,.5,.5,30)
text(s,'Teacher insight',8.75,5.47,3.5,.45,24,INK,True)
notes(s,'We are Tocken maxers, and this is Lecly: a course-aware study workspace that connects individual help with the next teaching decision. The surprising idea is that the same interaction can help a student reason through a problem and give the lecturer an aggregated signal about what needs revisiting, without opening that student’s conversation. We built both sides of that loop for Hackathon 2026; the effect on learning still needs a university pilot.', 'README.md; backend/src/backend/api/analytics.py; backend/src/backend/workers/tutor.py; backend/docs/spec.md (teacher access and privacy).')

# 2. Specific problem and the educational mechanism in one simple flow.
s=base(2,'Educational value')
text(s,'An answer alone does not\nshow understanding.',.65,1.17,12,1.35,40,INK,True)
labels=[('01','Teacher exercises'),('02','Student attempts'),('03','Graded feedback'),('04','Guiding hints')]
for i,(num,label) in enumerate(labels):
    x=.65+i*3.08
    box(s,x,3.18,2.78,2.12,MINT,True)
    text(s,num,x+.2,3.39,2,.4,17)
    text(s,label,x+.2,4.1,2.36,.9,26,INK,True)
    if i<3:text(s,'›',x+2.81,3.95,.25,.5,24)
text(s,'Retrieved from this course. Generated only when needed.',.68,5.88,11.8,.6,24)
notes(s,'The gap we target is the step between receiving an answer and demonstrating understanding: Lecly asks the student to attempt a question, grades that answer, and continues with a focused hint. Practice first retrieves complete exercises from the teacher’s subject materials, validates their wording against the source, and avoids repeating them in the same chat; generation fills gaps when suitable exercises are unavailable. In our verified Calculus example, the student moved from differentiating x squared to asking why the rule works, which the tutor answered with a difference-quotient hint rather than an entire worked solution.', 'backend/src/backend/services/practice_questions.py; backend/src/backend/prompts/tutoring.py; backend/src/backend/api/conversations.py; output/presentation/demo-output.json. This is a design rationale and prototype example, not a measured learning gain.')

# 3. Real student screen plus a readable verbatim excerpt.
s=base(3,'Working demo · student')
text(s,'Real worksheet. Real feedback.',.65,1.12,12,.8,38,INK,True)
box(s,.65,2.05,12.0,4.42,MINT,True)
image_region(s,'student.png',(625,295,1845,800),.78,2.18,11.74,4.16)
text(s,'Teacher exercise  →  Checked answer  →  Follow-up challenge',.7,6.62,12,.36,21)
notes(s,'This is an actual browser capture of the current frontend, backed by a separate demo schema and the configured AI providers, with no mocked UI responses. We uploaded a worksheet containing “Differentiate x squared,” waited for semantic indexing, retrieved that exact exercise, submitted 2x, and received correct feedback; the next question prompted a small hint about expanding the difference quotient. The configured stack uses deepseek-v4.1-flash for tutoring and grading, BGE-M3 embeddings with pgvector for subject-scoped retrieval, and saved chat history for continuity.', 'output/presentation/student.png and demo-output.json; backend/.env model names inspected without exposing keys; backend/src/backend/services/embeddings.py; backend/src/backend/services/llm.py. Screenshot captured 29 November 2026. One synthetic demo student; not pilot evidence.')

# 4. Teacher screen remains real: demo numbers explicitly qualified.
s=base(4,'Working demo · teacher')
text(s,'See the learning signals,\nkeep conversations private.',.65,1.12,12,1.2,36,INK,True)
image_region(s,'teacher.png',(550,350,1885,595),.65,2.60,12.0,2.22)
image_region(s,'teacher-detail.png',(550,650,1885,865),.65,4.94,12.0,1.72)
text(s,'Real demo data: 1 student, 1 answer. Learning impact remains unmeasured.',.7,6.75,12,.35,17)
notes(s,'The teacher view is populated from the interaction you just saw: background AI classification groups student questions by topic and meaning, while backend code calculates first-attempt results and keeps retries separate. The AI teaching summary uses those supplied aggregates and acknowledges limited evidence; teacher-facing analytics expose aggregates and paraphrased questions, with no API access to individual student conversations. This screen contains one synthetic student and one graded answer, so any displayed 100 percent is only a demo result and says nothing about effectiveness at university scale.', 'output/presentation/teacher.png and demo-output.json; backend/src/backend/api/analytics.py; backend/src/backend/workers/tutor.py; backend/docs/spec.md. Underlying data are synthetic inputs processed by the real application and providers.')

# 5. Four differentiated mechanisms, framed against familiar workflows.
s=base(5,'Why we win')
text(s,'Four reasons to choose Lecly.',.65,1.12,12,.8,38,INK,True)
cards=[('01','Teacher exercises first','generic generation'),('02','Aggregated teacher insight','isolated chats'),('03','First-attempt assessment','prompt counts'),('04','Read-only coding context','copy-paste')]
for i,(title,main,comparison) in enumerate(cards):
    x=.65+(i%2)*6.2; y=2.35+(i//2)*2.15
    box(s,x,y,5.82,1.88,MINT,True)
    text(s,title.upper(),x+.23,y+.2,5.35,.25,12)
    text(s,main,x+.23,y+.65,5.35,.45,25,INK,True)
    text(s,'vs. '+comparison,x+.23,y+1.28,5.35,.4,17)
notes(s,'Our advantages are concrete workflow differences: source-verified teacher exercises, a feedback loop to the lecturer, first-attempt and retry metrics, and an optional connection to a student’s actual local code. For programming courses, the implemented outbound WebSocket and MCP bridge let the tutor inspect bounded, read-only files in an explicitly attached directory; that connector was reviewed in code and tests but is not part of the live Calculus demonstration shown here. These comparisons describe the workflows Lecly supports, not an independently tested claim that every competing product lacks them.', 'backend/src/backend/services/practice_questions.py; backend/src/backend/api/analytics.py; backend/src/backend/remote_connect/; backend/src/cli/filesystem.py; backend/src/backend/services/project_tutor.py; backend/tests/unit/test_project_tutor.py; README.md. No competitor benchmark or speed/cost superiority claim.')

# 6. Concrete adoption path, with all unimplemented work marked next.
s=base(6,'Practical applicability',True)
text(s,'Start with one university course.',.65,1.18,12,1.0,40,PAPER,True)
steps=[('Teacher uploads','PDF / DOCX / text'),('Students join','Course code'),('Teacher reviews','Aggregate insights')]
for i,(title,desc) in enumerate(steps):
    x=.65+i*4.13
    box(s,x,2.85,3.75,1.72,MINT,True)
    text(s,title,x+.22,3.15,3.3,.45,24,INK,True)
    text(s,desc,x+.22,3.88,3.3,.4,19)
    if i<2:text(s,'→',x+3.79,3.4,.35,.5,25,PAPER)
text(s,'NEXT',.68,5.35,1.5,.4,13,MINT,True)
text(s,'Pilot learning outcomes · Measure cost · Validate privacy',.68,5.95,12,.65,25,PAPER,True)
notes(s,'A practical first deployment is one lecturer, existing course files, student enrollment by join code, and aggregate review before the next class; these flows already exist, while teacher accounts require trusted provisioning. The prototype runs with React, FastAPI and PostgreSQL, sends relevant text to configured external AI providers, and currently requires one backend worker for live project connections, so production privacy, operating cost and load still need validation. Our proposed next step is a university pilot that measures learning and teacher workload, establishes a cost per active student, and resolves institutional approval and SSO or LMS integration before expanding.', 'README.md (setup, enrollment, external providers, one-worker limit, no monetary budget enforcement); backend/src/backend/api/accounts.py; backend/src/backend/api/subjects.py; backend/src/backend/services/extraction.py; compose.yaml; backend/docs/spec.md (SSO outside MVP). Pilot, validation and integrations are proposed next steps, not completed work.')

prs.core_properties.title='Lecly — Every study question can improve the next lecture'
prs.core_properties.author='Tocken maxers'
prs.core_properties.subject='Hackathon 2026 · AI in Education: Enhancing the Quality of Learning'
prs.save(ROOT/'presentation.pptx')
print('Saved', ROOT/'presentation.pptx')
for i,slide in enumerate(prs.slides,1):
    assert slide.has_notes_slide
    for shape in slide.shapes:
        assert shape.left>=0 and shape.top>=0
        assert shape.left+shape.width<=prs.slide_width+10
        assert shape.top+shape.height<=prs.slide_height+10
print('Validated: six slides; notes on every slide; shapes within slide bounds.')
