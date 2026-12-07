-- Synthetic schema generated from release commit aef2654; contains no rows.
BEGIN TRANSACTION;
CREATE TABLE activity_logs (
	id INTEGER NOT NULL, 
	admin_username VARCHAR, 
	action VARCHAR, 
	target_id INTEGER, 
	target_name VARCHAR, 
	details VARCHAR, 
	timestamp DATETIME, 
	PRIMARY KEY (id)
);
CREATE TABLE attendances (
	id INTEGER NOT NULL, 
	session_id INTEGER, 
	student_id INTEGER, 
	status VARCHAR, 
	is_deleted BOOLEAN DEFAULT FALSE NOT NULL, 
	is_billed BOOLEAN, 
	excused BOOLEAN, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_attendance_session_student UNIQUE (session_id, student_id), 
	FOREIGN KEY(session_id) REFERENCES session_logs (id), 
	FOREIGN KEY(student_id) REFERENCES students (id)
);
CREATE TABLE automation_logs (
	id INTEGER NOT NULL, 
	rule_id INTEGER, 
	triggered_at DATETIME, 
	details VARCHAR, 
	PRIMARY KEY (id), 
	FOREIGN KEY(rule_id) REFERENCES automation_rules (id)
);
CREATE TABLE automation_rules (
	id INTEGER NOT NULL, 
	name VARCHAR, 
	condition_type VARCHAR, 
	threshold FLOAT, 
	action_type VARCHAR, 
	active BOOLEAN, 
	PRIMARY KEY (id)
);
CREATE TABLE branches (
	id INTEGER NOT NULL, 
	name VARCHAR, 
	address VARCHAR, 
	phone VARCHAR, 
	manager VARCHAR, 
	active BOOLEAN, 
	PRIMARY KEY (id)
);
CREATE TABLE class_deletion_requests (
	id INTEGER NOT NULL, 
	course_id INTEGER NOT NULL, 
	requested_by_role VARCHAR, 
	requested_by_user_id INTEGER, 
	requested_by_teacher_id INTEGER, 
	forgive_session_charges BOOLEAN, 
	status VARCHAR, 
	snapshot_json TEXT, 
	admin_note VARCHAR, 
	decided_by_user_id INTEGER, 
	created_at DATETIME, 
	decided_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(course_id) REFERENCES courses (id)
);
CREATE TABLE class_restore_logs (
	id INTEGER NOT NULL, 
	course_id INTEGER NOT NULL, 
	mode VARCHAR, 
	reason VARCHAR, 
	actor_user_id INTEGER, 
	actor_name VARCHAR, 
	pre_state_json TEXT, 
	finance_touched BOOLEAN NOT NULL, 
	restored_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(course_id) REFERENCES courses (id)
);
CREATE TABLE conversation_participants (
	id INTEGER NOT NULL, 
	conversation_id INTEGER, 
	user_id INTEGER, 
	role VARCHAR, 
	PRIMARY KEY (id), 
	FOREIGN KEY(conversation_id) REFERENCES conversations (id)
);
CREATE TABLE conversations (
	id INTEGER NOT NULL, 
	title VARCHAR, 
	type VARCHAR, 
	created_at DATETIME, 
	pinned_by VARCHAR, 
	PRIMARY KEY (id)
);
CREATE TABLE courses (
	id INTEGER NOT NULL, 
	title VARCHAR, 
	branch_id INTEGER, 
	code VARCHAR, 
	teacher_id INTEGER, 
	room_id INTEGER, 
	education_type VARCHAR, 
	grade_level VARCHAR, 
	gender_type VARCHAR, 
	class_type VARCHAR, 
	days_of_week VARCHAR, 
	class_time VARCHAR, 
	teacher_session_price BIGINT, 
	bg_color VARCHAR, 
	rule_prepay_institute BOOLEAN, 
	rule_prepay_teacher BOOLEAN, 
	rule_calc_absent BOOLEAN, 
	is_admin_approved BOOLEAN, 
	is_suspended BOOLEAN, 
	is_paused BOOLEAN, 
	capacity INTEGER, 
	rejection_reason TEXT, 
	pending_since DATETIME, 
	is_deleted BOOLEAN, 
	PRIMARY KEY (id), 
	FOREIGN KEY(branch_id) REFERENCES branches (id), 
	UNIQUE (code), 
	FOREIGN KEY(teacher_id) REFERENCES teachers (id), 
	FOREIGN KEY(room_id) REFERENCES rooms (id)
);
CREATE TABLE crm_leads (
	id INTEGER NOT NULL, 
	name VARCHAR, 
	mobile VARCHAR, 
	interested_course VARCHAR, 
	source VARCHAR, 
	status VARCHAR, 
	assigned_user VARCHAR, 
	notes VARCHAR, 
	next_follow_up VARCHAR, 
	created_at DATETIME, 
	branch_id INTEGER, 
	converted_at DATETIME, 
	converted_student_id INTEGER, 
	PRIMARY KEY (id), 
	FOREIGN KEY(branch_id) REFERENCES branches (id), 
	FOREIGN KEY(converted_student_id) REFERENCES students (id)
);
CREATE TABLE device_tokens (
	id INTEGER NOT NULL, 
	user_id INTEGER, 
	role VARCHAR, 
	token VARCHAR, 
	created_at DATETIME, 
	PRIMARY KEY (id)
);
CREATE TABLE enrollments (
	id INTEGER NOT NULL, 
	student_id INTEGER, 
	course_id INTEGER, 
	branch_id INTEGER, 
	register_date VARCHAR, 
	shift VARCHAR, 
	total_tuition BIGINT, 
	total_paid BIGINT, 
	discount_type VARCHAR, 
	discount_value BIGINT, 
	is_deleted BOOLEAN DEFAULT FALSE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(student_id) REFERENCES students (id), 
	FOREIGN KEY(course_id) REFERENCES courses (id), 
	FOREIGN KEY(branch_id) REFERENCES branches (id)
);
CREATE TABLE exam_attempts (
	id INTEGER NOT NULL, 
	exam_id INTEGER, 
	student_id INTEGER, 
	started_at DATETIME, 
	submitted_at DATETIME, 
	score FLOAT, 
	graded_by_teacher BOOLEAN, 
	PRIMARY KEY (id), 
	FOREIGN KEY(exam_id) REFERENCES exams (id), 
	FOREIGN KEY(student_id) REFERENCES students (id)
);
CREATE TABLE exam_questions (
	id INTEGER NOT NULL, 
	exam_id INTEGER, 
	question_text VARCHAR, 
	type VARCHAR, 
	options VARCHAR, 
	correct_answer VARCHAR, 
	score_weight FLOAT, 
	PRIMARY KEY (id), 
	FOREIGN KEY(exam_id) REFERENCES exams (id)
);
CREATE TABLE exams (
	id INTEGER NOT NULL, 
	title VARCHAR, 
	course_id INTEGER, 
	teacher_id INTEGER, 
	date VARCHAR, 
	duration INTEGER, 
	max_score FLOAT, 
	status VARCHAR, 
	PRIMARY KEY (id), 
	FOREIGN KEY(course_id) REFERENCES courses (id), 
	FOREIGN KEY(teacher_id) REFERENCES teachers (id)
);
CREATE TABLE financial_audit_logs (
	id INTEGER NOT NULL, 
	timestamp DATETIME NOT NULL, 
	user_id INTEGER, 
	username VARCHAR(100), 
	action VARCHAR(50) NOT NULL, 
	entity_type VARCHAR(50) NOT NULL, 
	entity_id INTEGER, 
	old_values TEXT, 
	new_values TEXT, 
	ip_address VARCHAR(45), 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id)
);
CREATE TABLE grades (
	id INTEGER NOT NULL, 
	student_id INTEGER, 
	course_id INTEGER, 
	teacher_id INTEGER, 
	exam_title VARCHAR, 
	score FLOAT, 
	max_score FLOAT, 
	date VARCHAR, 
	description VARCHAR, 
	PRIMARY KEY (id), 
	FOREIGN KEY(student_id) REFERENCES students (id), 
	FOREIGN KEY(course_id) REFERENCES courses (id), 
	FOREIGN KEY(teacher_id) REFERENCES teachers (id)
);
CREATE TABLE homework_submissions (
	id INTEGER NOT NULL, 
	homework_id INTEGER, 
	student_id INTEGER, 
	file_path VARCHAR, 
	status VARCHAR, 
	score FLOAT, 
	feedback VARCHAR, 
	submitted_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(homework_id) REFERENCES homeworks (id), 
	FOREIGN KEY(student_id) REFERENCES students (id)
);
CREATE TABLE homeworks (
	id INTEGER NOT NULL, 
	course_id INTEGER, 
	teacher_id INTEGER, 
	title VARCHAR, 
	description VARCHAR, 
	created_at DATETIME, 
	due_date VARCHAR, 
	max_score FLOAT, 
	status VARCHAR, 
	PRIMARY KEY (id), 
	FOREIGN KEY(course_id) REFERENCES courses (id), 
	FOREIGN KEY(teacher_id) REFERENCES teachers (id)
);
CREATE TABLE installments (
	id INTEGER NOT NULL, 
	enrollment_id INTEGER, 
	amount BIGINT, 
	due_date VARCHAR, 
	is_paid BOOLEAN, 
	paid_at VARCHAR, 
	paid_amount BIGINT, 
	is_deleted BOOLEAN DEFAULT FALSE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(enrollment_id) REFERENCES enrollments (id)
);
CREATE TABLE institute_settings (
	id INTEGER NOT NULL, 
	name VARCHAR, 
	logo_path VARCHAR, 
	address VARCHAR, 
	phone VARCHAR, 
	official_email VARCHAR, 
	footer_text VARCHAR, 
	card_number VARCHAR, 
	manager_mobile_1 VARCHAR, 
	manager_mobile_2 VARCHAR, 
	card_number_1 VARCHAR, 
	card_holder_1 VARCHAR, 
	card_number_2 VARCHAR, 
	card_holder_2 VARCHAR, 
	teachers_active BOOLEAN, 
	live_session_max_minutes INTEGER, 
	teacher_settlement_alert_days INTEGER, 
	PRIMARY KEY (id)
);
CREATE TABLE institute_shares (
	id INTEGER NOT NULL, 
	count_1 BIGINT, 
	count_2 BIGINT, 
	count_3 BIGINT, 
	count_4 BIGINT, 
	count_5 BIGINT, 
	count_6 BIGINT, 
	count_7 BIGINT, 
	count_8 BIGINT, 
	count_9 BIGINT, 
	count_10 BIGINT, 
	count_11 BIGINT, 
	count_12 BIGINT, 
	count_13 BIGINT, 
	count_14 BIGINT, 
	count_15 BIGINT, 
	PRIMARY KEY (id)
);
CREATE TABLE live_sessions (
	id INTEGER NOT NULL, 
	course_id INTEGER, 
	teacher_id INTEGER, 
	status VARCHAR, 
	start_time VARCHAR, 
	end_time VARCHAR, 
	ended_automatically BOOLEAN, 
	started_at_ts BIGINT, 
	live_roster TEXT, 
	PRIMARY KEY (id), 
	FOREIGN KEY(course_id) REFERENCES courses (id), 
	FOREIGN KEY(teacher_id) REFERENCES teachers (id)
);
CREATE TABLE login_attempts (
	id INTEGER NOT NULL, 
	mobile VARCHAR, 
	attempted_at DATETIME, 
	ip VARCHAR, 
	PRIMARY KEY (id)
);
CREATE TABLE messages (
	id INTEGER NOT NULL, 
	conversation_id INTEGER, 
	sender_id INTEGER, 
	sender_role VARCHAR, 
	body VARCHAR, 
	attachment VARCHAR, 
	created_at DATETIME, 
	is_deleted BOOLEAN, 
	PRIMARY KEY (id), 
	FOREIGN KEY(conversation_id) REFERENCES conversations (id)
);
CREATE TABLE notifications (
	id INTEGER NOT NULL, 
	recipient_user_id INTEGER, 
	recipient_role VARCHAR, 
	type VARCHAR, 
	title VARCHAR, 
	body VARCHAR, 
	data VARCHAR, 
	is_read BOOLEAN, 
	created_at DATETIME, 
	scheduled_at DATETIME, 
	priority INTEGER, 
	PRIMARY KEY (id)
);
CREATE TABLE parent_otps (
	id INTEGER NOT NULL, 
	mobile VARCHAR, 
	otp VARCHAR, 
	created_at DATETIME, 
	expires_at DATETIME, 
	is_used BOOLEAN, 
	attempts INTEGER, 
	is_locked BOOLEAN, 
	locked_until DATETIME, 
	PRIMARY KEY (id)
);
CREATE TABLE payments (
	id INTEGER NOT NULL, 
	internal_transaction_id VARCHAR, 
	gateway_reference VARCHAR, 
	tracking_code VARCHAR, 
	amount BIGINT, 
	status VARCHAR, 
	created_at DATETIME, 
	paid_at DATETIME, 
	student_id INTEGER, 
	enrollment_id INTEGER, 
	installment_id INTEGER, 
	target_wallet VARCHAR, 
	description VARCHAR, 
	gateway VARCHAR, 
	claimed_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(student_id) REFERENCES students (id), 
	FOREIGN KEY(enrollment_id) REFERENCES enrollments (id), 
	FOREIGN KEY(installment_id) REFERENCES installments (id)
);
CREATE TABLE pricing_table (
	id INTEGER NOT NULL, 
	category VARCHAR, 
	count_1 INTEGER, 
	count_2 INTEGER, 
	count_3 INTEGER, 
	count_4 INTEGER, 
	count_5 INTEGER, 
	PRIMARY KEY (id)
);
CREATE TABLE resource_bookings (
	id INTEGER NOT NULL, 
	resource_id INTEGER, 
	course_id INTEGER, 
	days_of_week VARCHAR, 
	class_time VARCHAR, 
	PRIMARY KEY (id), 
	FOREIGN KEY(resource_id) REFERENCES resources (id), 
	FOREIGN KEY(course_id) REFERENCES courses (id)
);
CREATE TABLE resources (
	id INTEGER NOT NULL, 
	name VARCHAR, 
	type VARCHAR, 
	serial_code VARCHAR, 
	branch_id INTEGER, 
	active BOOLEAN, 
	PRIMARY KEY (id), 
	FOREIGN KEY(branch_id) REFERENCES branches (id)
);
CREATE TABLE rooms (
	id INTEGER NOT NULL, 
	name VARCHAR, 
	capacity INTEGER, 
	location VARCHAR, 
	equipment VARCHAR, 
	active BOOLEAN, 
	branch_id INTEGER, 
	PRIMARY KEY (id), 
	FOREIGN KEY(branch_id) REFERENCES branches (id)
);
CREATE TABLE sequence_counters (
	id INTEGER NOT NULL, 
	name VARCHAR, 
	current_value INTEGER, 
	PRIMARY KEY (id)
);
CREATE TABLE session_logs (
	is_deleted BOOLEAN DEFAULT FALSE NOT NULL, 
	id INTEGER NOT NULL, 
	session_code INTEGER, 
	course_id INTEGER, 
	date VARCHAR, 
	time VARCHAR, 
	final_teacher_cost BIGINT, 
	final_institute_share BIGINT, 
	cost_per_student BIGINT, 
	absent_penalty_teacher BIGINT, 
	absent_penalty_institute BIGINT, 
	is_penalty_settled BOOLEAN, 
	attendee_count INTEGER, 
	status VARCHAR, 
	start_time VARCHAR, 
	end_time VARCHAR, 
	PRIMARY KEY (id), 
	FOREIGN KEY(course_id) REFERENCES courses (id)
);
CREATE TABLE settlements (
	id INTEGER NOT NULL, 
	teacher_id INTEGER, 
	total_amount BIGINT, 
	session_count INTEGER, 
	session_ids_json TEXT, 
	payout_transaction_id INTEGER, 
	is_reversed BOOLEAN, 
	reversal_reason TEXT, 
	reversed_at DATETIME, 
	settled_at DATETIME, 
	settled_by_user_id INTEGER, 
	PRIMARY KEY (id), 
	FOREIGN KEY(teacher_id) REFERENCES teachers (id), 
	FOREIGN KEY(settled_by_user_id) REFERENCES users (id)
);
CREATE TABLE sms_logs (
	id INTEGER NOT NULL, 
	target_group VARCHAR, 
	message_text VARCHAR, 
	sent_count INTEGER, 
	date VARCHAR, 
	PRIMARY KEY (id)
);
CREATE TABLE students (
	id INTEGER NOT NULL, 
	student_code INTEGER, 
	branch_id INTEGER, 
	user_id INTEGER, 
	parent_user_id INTEGER, 
	first_name VARCHAR, 
	last_name VARCHAR, 
	father_name VARCHAR, 
	national_code VARCHAR, 
	birth_date VARCHAR, 
	wallet_teacher BIGINT, 
	wallet_institute BIGINT, 
	student_mobile VARCHAR, 
	parent_mobile VARCHAR, 
	home_phone VARCHAR, 
	address TEXT, 
	study_status VARCHAR, 
	gender VARCHAR, 
	is_suspended BOOLEAN, 
	is_deleted BOOLEAN DEFAULT FALSE NOT NULL, 
	wallet_balance BIGINT, 
	profile_image VARCHAR, 
	version INTEGER, 
	PRIMARY KEY (id), 
	FOREIGN KEY(branch_id) REFERENCES branches (id), 
	FOREIGN KEY(user_id) REFERENCES users (id), 
	FOREIGN KEY(parent_user_id) REFERENCES users (id), 
	UNIQUE (national_code)
);
CREATE TABLE teachers (
	id INTEGER NOT NULL, 
	teacher_code INTEGER, 
	password VARCHAR, 
	is_approved BOOLEAN, 
	is_suspended BOOLEAN, 
	is_deleted BOOLEAN DEFAULT FALSE NOT NULL, 
	branch_id INTEGER, 
	first_name VARCHAR, 
	last_name VARCHAR, 
	father_name VARCHAR, 
	national_code VARCHAR, 
	birth_date VARCHAR, 
	mobile VARCHAR, 
	home_phone VARCHAR, 
	marital_status VARCHAR, 
	gender VARCHAR, 
	employment_type VARCHAR, 
	card_number VARCHAR, 
	profile_image VARCHAR, 
	wallet_balance BIGINT, 
	version INTEGER, 
	PRIMARY KEY (id), 
	FOREIGN KEY(branch_id) REFERENCES branches (id), 
	UNIQUE (national_code), 
	UNIQUE (mobile)
);
CREATE TABLE transaction_installment_allocations (
	id INTEGER NOT NULL, 
	transaction_id INTEGER NOT NULL, 
	installment_id INTEGER NOT NULL, 
	amount BIGINT NOT NULL, 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(transaction_id) REFERENCES transactions (id), 
	FOREIGN KEY(installment_id) REFERENCES installments (id)
);
CREATE TABLE transactions (
	id INTEGER NOT NULL, 
	remittance_number INTEGER, 
	branch_id INTEGER, 
	session_id INTEGER, 
	settlement_id INTEGER, 
	student_id INTEGER, 
	enrollment_id INTEGER, 
	course_id INTEGER, 
	amount BIGINT, 
	payment_method VARCHAR, 
	tracking_code VARCHAR, 
	date VARCHAR, 
	receiver VARCHAR, 
	description VARCHAR, 
	type VARCHAR, 
	share_teacher BIGINT, 
	share_institute BIGINT, 
	target_wallet VARCHAR, 
	idempotency_key VARCHAR, 
	sessions_covered INTEGER, 
	is_deleted BOOLEAN, 
	is_reversed BOOLEAN, 
	PRIMARY KEY (id), 
	FOREIGN KEY(branch_id) REFERENCES branches (id), 
	FOREIGN KEY(session_id) REFERENCES session_logs (id), 
	FOREIGN KEY(student_id) REFERENCES students (id), 
	FOREIGN KEY(enrollment_id) REFERENCES enrollments (id), 
	FOREIGN KEY(course_id) REFERENCES courses (id)
);
CREATE TABLE user_sessions (
	id INTEGER NOT NULL, 
	token VARCHAR, 
	user_id INTEGER, 
	teacher_id INTEGER, 
	sub_role VARCHAR, 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id), 
	FOREIGN KEY(teacher_id) REFERENCES teachers (id)
);
CREATE TABLE users (
	id INTEGER NOT NULL, 
	username VARCHAR, 
	password VARCHAR, 
	full_name VARCHAR, 
	role VARCHAR, 
	sub_role VARCHAR, 
	branch_id INTEGER, 
	PRIMARY KEY (id), 
	UNIQUE (username), 
	FOREIGN KEY(branch_id) REFERENCES branches (id)
);
CREATE INDEX ix_branches_id ON branches (id);
CREATE INDEX ix_branches_name ON branches (name);
CREATE INDEX ix_sms_logs_id ON sms_logs (id);
CREATE INDEX ix_institute_shares_id ON institute_shares (id);
CREATE INDEX ix_parent_otps_mobile ON parent_otps (mobile);
CREATE INDEX ix_parent_otps_id ON parent_otps (id);
CREATE INDEX ix_login_attempts_mobile ON login_attempts (mobile);
CREATE INDEX ix_login_attempts_attempted_at ON login_attempts (attempted_at);
CREATE INDEX ix_login_attempts_id ON login_attempts (id);
CREATE INDEX ix_activity_logs_id ON activity_logs (id);
CREATE INDEX ix_notifications_id ON notifications (id);
CREATE INDEX ix_device_tokens_id ON device_tokens (id);
CREATE UNIQUE INDEX ix_device_tokens_token ON device_tokens (token);
CREATE INDEX ix_conversations_id ON conversations (id);
CREATE INDEX ix_institute_settings_id ON institute_settings (id);
CREATE INDEX ix_pricing_table_id ON pricing_table (id);
CREATE UNIQUE INDEX ix_pricing_table_category ON pricing_table (category);
CREATE INDEX ix_sequence_counters_id ON sequence_counters (id);
CREATE UNIQUE INDEX ix_sequence_counters_name ON sequence_counters (name);
CREATE INDEX ix_automation_rules_id ON automation_rules (id);
CREATE INDEX ix_users_id ON users (id);
CREATE UNIQUE INDEX ix_teachers_teacher_code ON teachers (teacher_code);
CREATE INDEX ix_teachers_id ON teachers (id);
CREATE INDEX ix_rooms_id ON rooms (id);
CREATE UNIQUE INDEX ix_resources_serial_code ON resources (serial_code);
CREATE INDEX ix_resources_id ON resources (id);
CREATE INDEX ix_conversation_participants_id ON conversation_participants (id);
CREATE INDEX ix_messages_id ON messages (id);
CREATE INDEX ix_automation_logs_id ON automation_logs (id);
CREATE UNIQUE INDEX ix_user_sessions_token ON user_sessions (token);
CREATE INDEX ix_user_sessions_id ON user_sessions (id);
CREATE INDEX ix_students_id ON students (id);
CREATE UNIQUE INDEX ix_students_student_code ON students (student_code);
CREATE INDEX ix_courses_id ON courses (id);
CREATE INDEX ix_settlements_id ON settlements (id);
CREATE INDEX ix_fin_audit_timestamp ON financial_audit_logs (timestamp);
CREATE INDEX ix_financial_audit_logs_id ON financial_audit_logs (id);
CREATE INDEX ix_fin_audit_entity ON financial_audit_logs (entity_type, entity_id);
CREATE INDEX ix_fin_audit_user ON financial_audit_logs (user_id);
CREATE INDEX ix_fin_audit_action ON financial_audit_logs (action);
CREATE INDEX ix_enrollments_id ON enrollments (id);
CREATE UNIQUE INDEX uq_session_course_date_active ON session_logs (course_id, date) WHERE is_deleted = FALSE;
CREATE UNIQUE INDEX ix_session_logs_session_code ON session_logs (session_code);
CREATE INDEX ix_session_logs_id ON session_logs (id);
CREATE INDEX ix_live_sessions_id ON live_sessions (id);
CREATE INDEX ix_grades_id ON grades (id);
CREATE INDEX ix_homeworks_id ON homeworks (id);
CREATE INDEX ix_resource_bookings_id ON resource_bookings (id);
CREATE INDEX ix_exams_id ON exams (id);
CREATE INDEX ix_crm_leads_id ON crm_leads (id);
CREATE INDEX ix_class_restore_logs_course_id ON class_restore_logs (course_id);
CREATE INDEX ix_class_restore_logs_id ON class_restore_logs (id);
CREATE INDEX ix_class_deletion_requests_course_id ON class_deletion_requests (course_id);
CREATE INDEX ix_class_deletion_requests_id ON class_deletion_requests (id);
CREATE INDEX ix_transactions_id ON transactions (id);
CREATE INDEX ix_transactions_idempotency_key ON transactions (idempotency_key);
CREATE INDEX ix_transactions_remittance_number ON transactions (remittance_number);
CREATE INDEX ix_transactions_student_date ON transactions (student_id, date);
CREATE INDEX ix_transactions_settlement_id ON transactions (settlement_id);
CREATE INDEX ix_attendances_id ON attendances (id);
CREATE INDEX ix_installments_id ON installments (id);
CREATE INDEX ix_homework_submissions_id ON homework_submissions (id);
CREATE INDEX ix_exam_questions_id ON exam_questions (id);
CREATE INDEX ix_exam_attempts_id ON exam_attempts (id);
CREATE UNIQUE INDEX ix_payments_internal_transaction_id ON payments (internal_transaction_id);
CREATE INDEX ix_payments_id ON payments (id);
CREATE INDEX ix_transaction_installment_allocations_id ON transaction_installment_allocations (id);
CREATE INDEX ix_alloc_transaction ON transaction_installment_allocations (transaction_id);
CREATE INDEX ix_alloc_installment ON transaction_installment_allocations (installment_id);
COMMIT;
