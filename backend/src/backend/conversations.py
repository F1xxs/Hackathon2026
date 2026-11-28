"""Student-owned conversations and durable, idempotent practice attempts."""
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request, Response
from psycopg.types.json import Jsonb
from pydantic import Field, ValidationError, model_validator

from backend.accounts import CurrentUser, Input, require_role, subject_access
from backend.llm import GeneratedQuestion, Grade, TutorReply
from backend.tutor_common import ApiError, database, generation_lock, paginate, uid

router = APIRouter(prefix='/api', tags=['tutor'])


class NewChat(Input):
    title: str = Field(default='New chat', min_length=1, max_length=200)


class NewMessage(Input):
    content: str = Field(min_length=1, max_length=20000)
    client_message_id: str = Field(min_length=1,max_length=100)


class NewTest(Input):
    client_request_id: str = Field(min_length=1,max_length=100)
    topic_id: str | None = None
    source_preference: Literal['auto','course_material','ai_generated'] = 'auto'


class Answer(Input):
    selected_option_id: str | None = Field(default=None,min_length=1,max_length=100)
    text: str | None = Field(default=None,min_length=1,max_length=10000)

    @model_validator(mode='after')
    def one_answer(self):
        if (self.selected_option_id is None) == (self.text is None):
            raise ValueError('Provide exactly one answer field')
        return self


class NewAttempt(Input):
    client_attempt_id: str = Field(min_length=1,max_length=100)
    answer: Answer


def owned_chat(conn, chat_id: str, user: dict) -> dict:
    require_role(user, 'student')
    chat = conn.execute('SELECT * FROM chats WHERE id=%s AND user_id=%s', (chat_id,user['id'])).fetchone()
    if not chat:
        raise ApiError(404, 'not_found', 'Chat not found.')
    subject_access(conn, chat['subject_id'], user, 'student')
    return chat


def public_message(row: dict) -> dict:
    return {key:row[key] for key in ('id','role','content','created_at','test')}


def topic_exists(conn, subject_id: str, topic_id: str) -> None:
    if not conn.execute('SELECT id FROM topics WHERE id=%s AND subject_id=%s', (topic_id,subject_id)).fetchone():
        raise ApiError(404, 'not_found', 'Topic not found.')


def context(conn, chat: dict) -> dict:
    messages = conn.execute('SELECT role,content FROM chat_messages WHERE chat_id=%s ORDER BY created_at DESC,id DESC LIMIT 30', (chat['id'],)).fetchall()
    # Material scope is enforced by the subject's unique collection mapping.
    material = conn.execute('''SELECT c.text FROM chunks c JOIN documents d ON d.id=c.document_id
        JOIN subjects s ON s.collection=d.collection WHERE s.id=%s AND d.status='ready'
        ORDER BY d.id,c.ordinal LIMIT 8''', (chat['subject_id'],)).fetchall()
    topics = conn.execute('SELECT id,name FROM topics WHERE subject_id=%s ORDER BY name', (chat['subject_id'],)).fetchall()
    return {'conversation':list(reversed(messages)), 'materials':[r['text'] for r in material], 'topics':topics}


def save_question(conn, subject_id: str, question: GeneratedQuestion) -> dict:
    topic_exists(conn, subject_id, question.topic_id)
    public = question.model_dump(exclude={'answer_key','rubric'})
    public['source'] = {'type':'ai_generated','material_id':None,'title':None}
    return conn.execute('''INSERT INTO practice_questions(id,version,subject_id,topic_id,public,answer_key,rubric)
        VALUES (%s,1,%s,%s,%s,%s,%s) RETURNING *''',
        (uid('question'),subject_id,question.topic_id,Jsonb(public),question.answer_key,question.rubric)).fetchone()


def present(conn, chat: dict, question: dict, request_body: dict, client_id: str | None) -> dict:
    row = conn.execute('''INSERT INTO test_presentations(id,chat_id,question_id,question_version,client_request_id,request)
        VALUES (%s,%s,%s,%s,%s,%s) RETURNING *''',
        (uid('test'),chat['id'],question['id'],question['version'],client_id,Jsonb(request_body))).fetchone()
    return public_test(row, question)


def public_test(presentation: dict, question: dict) -> dict:
    return {**question['public'],'test_id':presentation['id'], 'question_id':question['id'], 'question_version':question['version'], 'presented_at':presentation['presented_at'].isoformat()}


def load_test(conn, chat_id: str, test_id: str) -> tuple[dict,dict]:
    presentation = conn.execute('SELECT * FROM test_presentations WHERE id=%s AND chat_id=%s', (test_id,chat_id)).fetchone()
    if not presentation:
        raise ApiError(404,'not_found','Test not found.')
    question = conn.execute('SELECT * FROM practice_questions WHERE id=%s AND version=%s', (presentation['question_id'],presentation['question_version'])).fetchone()
    return presentation, question


def attempt_public(row: dict) -> dict:
    return {'attempt_id':row['id'], **{k:row[k] for k in ('test_id','question_id','question_version','attempt_number','submitted_at','grading_status','result','grading_method','feedback')}}


def grade_attempt(conn, llm, question: dict, row: dict) -> dict:
    try:
        if question['public']['answer_type'] == 'single_choice':
            correct = row['answer']['selected_option_id'] == question['answer_key']
            grade = Grade(result='correct' if correct else 'incorrect', feedback='Correct. Explain why this answer follows from the rule.' if correct else 'Not quite. Revisit the relevant rule and try again.')
        else:
            grade = Grade.model_validate(llm.complete('grade', {'question':question['public'], 'rubric':question['rubric'], 'answer':row['answer']}))
        return conn.execute("UPDATE test_attempts SET grading_status='completed',result=%s,feedback=%s WHERE id=%s RETURNING *", (grade.result,grade.feedback,row['id'])).fetchone()
    except (ApiError, ValidationError):
        return conn.execute("UPDATE test_attempts SET grading_status='failed' WHERE id=%s RETURNING *", (row['id'],)).fetchone()


@router.post('/subjects/{subject_id}/chats', status_code=201)
def create_chat(subject_id: str, body: NewChat, request: Request, user: CurrentUser) -> dict:
    with database(request).connection() as conn:
        subject_access(conn, subject_id, user, 'student')
        return conn.execute('INSERT INTO chats(id,subject_id,user_id,title) VALUES (%s,%s,%s,%s) RETURNING id,subject_id,title,created_at', (uid('chat'),subject_id,user['id'],body.title)).fetchone()


@router.get('/subjects/{subject_id}/chats')
def list_chats(subject_id: str, request: Request, user: CurrentUser, limit: Annotated[int,Query(ge=1,le=100)]=20, cursor: str | None=None) -> dict:
    with database(request).connection() as conn:
        subject_access(conn, subject_id, user, 'student')
        rows = conn.execute('SELECT id,subject_id,title,created_at FROM chats WHERE subject_id=%s AND user_id=%s ORDER BY updated_at DESC,id', (subject_id,user['id'])).fetchall()
    return paginate(rows,limit,cursor,'chats:'+subject_id+':'+user['id'])


@router.get('/chats/{chat_id}/messages')
def messages(chat_id: str, request: Request, user: CurrentUser, limit: Annotated[int,Query(ge=1,le=100)]=50, cursor: str | None=None) -> dict:
    with database(request).connection() as conn:
        owned_chat(conn, chat_id,user)
        rows = conn.execute('SELECT * FROM chat_messages WHERE chat_id=%s ORDER BY created_at,id', (chat_id,)).fetchall()
    return paginate([public_message(r) for r in rows],limit,cursor,'messages:'+chat_id)


@router.post('/chats/{chat_id}/messages', status_code=201)
def send_message(chat_id: str, body: NewMessage, request: Request, response: Response, user: CurrentUser) -> dict:
    db = database(request)
    with db.connection() as conn:
        owned_chat(conn,chat_id,user)
    with generation_lock(db, 'chat:'+chat_id) as conn:
        chat = owned_chat(conn,chat_id,user)
        msg = conn.execute('SELECT * FROM chat_messages WHERE chat_id=%s AND client_message_id=%s', (chat_id,body.client_message_id)).fetchone()
        if msg and msg['content'] != body.content:
            raise ApiError(409,'idempotency_conflict','This message ID already has different content.')
        reply = conn.execute('SELECT * FROM chat_messages WHERE reply_to=%s', (msg['id'],)).fetchone() if msg else None
        if reply:
            response.status_code = 200
        else:
            if not msg:
                msg = conn.execute("INSERT INTO chat_messages(id,chat_id,role,content,client_message_id) VALUES (%s,%s,'user',%s,%s) RETURNING *", (uid('msg'),chat_id,body.content,body.client_message_id)).fetchone()
                conn.execute('UPDATE chats SET updated_at=clock_timestamp() WHERE id=%s', (chat_id,))
            conn.commit()
            try:
                generated = TutorReply.model_validate(request.app.state.llm.complete('tutor', context(conn,chat)))
                test = None
                if generated.question:
                    question = save_question(conn,chat['subject_id'],generated.question)
                    test = present(conn,chat,question,{},None)
                reply = conn.execute("INSERT INTO chat_messages(id,chat_id,role,content,reply_to,test,analytics_status) VALUES (%s,%s,'assistant',%s,%s,%s,'completed') RETURNING *", (uid('msg'),chat_id,generated.content,msg['id'],Jsonb(test))).fetchone()
                conn.execute('UPDATE chats SET updated_at=clock_timestamp() WHERE id=%s', (chat_id,))
                conn.commit()
            except (ApiError, ValidationError) as exc:
                status = exc.status if isinstance(exc,ApiError) and exc.status in (502,504) else 502
                raise ApiError(status,'llm_timeout' if status==504 else 'llm_unavailable','The tutor could not respond. Retry this request.',user_message_id=msg['id']) from None
    return {'user_message':public_message(msg),'assistant_message':public_message(reply),'response_status':'completed','analytics_status':msg['analytics_status']}


@router.post('/chats/{chat_id}/tests', status_code=201)
def new_test(chat_id: str, body: NewTest, request: Request, response: Response, user: CurrentUser) -> dict:
    db = database(request)
    with db.connection() as conn:
        owned_chat(conn,chat_id,user)
    with generation_lock(db,'chat:'+chat_id) as conn:
        chat = owned_chat(conn,chat_id,user)
        old = conn.execute('SELECT * FROM test_presentations WHERE chat_id=%s AND client_request_id=%s', (chat_id,body.client_request_id)).fetchone()
        if old:
            if old['request'] != body.model_dump():
                raise ApiError(409,'idempotency_conflict','This request ID already has a different payload.')
            _,question = load_test(conn,chat_id,old['id'])
            response.status_code = 200
            return public_test(old,question)
        if body.topic_id:
            topic_exists(conn,chat['subject_id'],body.topic_id)
        selected_topic = body.topic_id
        if not selected_topic:
            latest = conn.execute("SELECT topic_id FROM chat_messages WHERE chat_id=%s AND topic_id IS NOT NULL ORDER BY created_at DESC LIMIT 1", (chat_id,)).fetchone()
            selected_topic = latest['topic_id'] if latest else None
        question = None
        if body.source_preference != 'ai_generated':
            question = conn.execute("""SELECT * FROM practice_questions WHERE subject_id=%s
                AND public->'source'->>'type'='course_material' AND (%s::text IS NULL OR topic_id=%s)
                ORDER BY id,version DESC LIMIT 1""", (chat['subject_id'],selected_topic,selected_topic)).fetchone()
        if not question and body.source_preference == 'course_material':
            raise ApiError(404,'question_unavailable','No suitable material question is available.')
        if not question:
            payload = context(conn,chat)
            # A first practice request may precede asynchronous topic discovery.
            if not payload['topics']:
                conn.execute('INSERT INTO topics(id,subject_id,name) VALUES (%s,%s,%s) ON CONFLICT(subject_id,name) DO NOTHING', (uid('topic'),chat['subject_id'],'General practice'))
                payload = context(conn,chat)
            payload['requested_topic_id'] = selected_topic
            try:
                generated = GeneratedQuestion.model_validate(request.app.state.llm.complete('question',payload))
                if selected_topic and generated.topic_id != selected_topic:
                    raise ValueError('Wrong topic')
                question = save_question(conn,chat['subject_id'],generated)
            except (ValidationError,ValueError):
                raise ApiError(502,'llm_unavailable','The tutor returned an invalid practice question.') from None
        result = present(conn,chat,question,body.model_dump(),body.client_request_id)
        conn.execute("INSERT INTO chat_messages(id,chat_id,role,content,test,analytics_status) VALUES (%s,%s,'assistant',%s,%s,'completed')", (uid('msg'),chat_id,result['question_text'],Jsonb(result)))
        conn.execute('UPDATE chats SET updated_at=clock_timestamp() WHERE id=%s', (chat_id,))
        conn.commit()
        return result


@router.get('/chats/{chat_id}/tests/{test_id}')
def test_detail(chat_id: str,test_id: str,request: Request,user: CurrentUser) -> dict:
    with database(request).connection() as conn:
        owned_chat(conn,chat_id,user)
        presentation, question = load_test(conn,chat_id,test_id)
        attempts = conn.execute('SELECT * FROM test_attempts WHERE test_id=%s ORDER BY submitted_at,id', (test_id,)).fetchall()
    return {'test':public_test(presentation,question),'attempts':[attempt_public(a) for a in attempts]}


@router.post('/chats/{chat_id}/tests/{test_id}/attempts',status_code=201)
def submit_attempt(chat_id: str,test_id: str,body: NewAttempt,request: Request,response: Response,user: CurrentUser) -> dict:
    db = database(request)
    with db.connection() as conn:
        owned_chat(conn,chat_id,user)
        presentation, question = load_test(conn,chat_id,test_id)
    with generation_lock(db,'attempt:'+user['id']+':'+question['id']+':'+str(question['version'])) as conn:
        owned_chat(conn,chat_id,user)
        row = conn.execute('SELECT * FROM test_attempts WHERE test_id=%s AND client_attempt_id=%s', (test_id,body.client_attempt_id)).fetchone()
        answer = body.answer.model_dump(exclude_none=True)
        if row:
            if row['answer'] != answer:
                raise ApiError(409,'idempotency_conflict','This attempt ID already has a different answer.')
            response.status_code = 200
            return attempt_public(row)
        single = question['public']['answer_type'] == 'single_choice'
        if single and (body.answer.selected_option_id not in [o['id'] for o in question['public']['options']]) or not single and body.answer.text is None:
            raise ApiError(422,'invalid_answer','Answer does not match the question type or options.')
        number = conn.execute('SELECT coalesce(max(attempt_number),0)+1 AS n FROM test_attempts WHERE user_id=%s AND question_id=%s AND question_version=%s', (user['id'],question['id'],question['version'])).fetchone()['n']
        row = conn.execute('''INSERT INTO test_attempts(id,test_id,user_id,question_id,question_version,client_attempt_id,answer,attempt_number,grading_method)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *''', (uid('attempt'),test_id,user['id'],question['id'],question['version'],body.client_attempt_id,Jsonb(answer),number,'answer_key' if single else 'ai')).fetchone()
        conn.execute('UPDATE chats SET updated_at=clock_timestamp() WHERE id=%s', (chat_id,))
        conn.commit()
        row = grade_attempt(conn,request.app.state.llm,question,row)
        conn.commit()
        if row['grading_status'] != 'completed':
            response.status_code = 202
        return attempt_public(row)
