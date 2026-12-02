-- Tables created by the project (SQLite dialect). Generated from the migrations.

CREATE TABLE "djangoapp_category" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "name" varchar(50) NOT NULL UNIQUE, "icon" varchar(8) NOT NULL, "description" varchar(200) NOT NULL);

CREATE TABLE "djangoapp_event" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "title" varchar(100) NOT NULL, "description" text NOT NULL, "venue" varchar(120) NOT NULL, "event_date" date NOT NULL, "start_time" time NOT NULL, "registration_deadline" date NOT NULL, "fee" decimal NOT NULL, "capacity" integer unsigned NOT NULL CHECK ("capacity" >= 0), "created_at" datetime NOT NULL, "category_id" bigint NOT NULL REFERENCES "djangoapp_category" ("id") DEFERRABLE INITIALLY DEFERRED, "created_by_id" integer NULL REFERENCES "auth_user" ("id") DEFERRABLE INITIALLY DEFERRED, CONSTRAINT "unique_event_title_per_date" UNIQUE ("title", "event_date"), CONSTRAINT "event_fee_not_negative" CHECK ("fee" >= '0'), CONSTRAINT "event_capacity_positive" CHECK ("capacity" > 0), CONSTRAINT "deadline_on_or_before_event_date" CHECK ("registration_deadline" <= ("event_date")));

CREATE INDEX "djangoapp_event_category_id_bb606840" ON "djangoapp_event" ("category_id");

CREATE INDEX "djangoapp_event_created_by_id_ead7e486" ON "djangoapp_event" ("created_by_id");

CREATE TABLE "djangoapp_registration" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "name" varchar(150) NOT NULL, "email" varchar(254) NOT NULL, "phone" varchar(10) NOT NULL, "department" varchar(20) NOT NULL, "gender" varchar(10) NOT NULL, "photo" varchar(100) NOT NULL, "status" varchar(10) NOT NULL, "registered_at" datetime NOT NULL, "event_id" bigint NOT NULL REFERENCES "djangoapp_event" ("id") DEFERRABLE INITIALLY DEFERRED, "user_id" integer NOT NULL REFERENCES "auth_user" ("id") DEFERRABLE INITIALLY DEFERRED, CONSTRAINT "one_registration_per_user_per_event" UNIQUE ("user_id", "event_id"));

CREATE INDEX "djangoapp_registration_event_id_0d478ec3" ON "djangoapp_registration" ("event_id");

CREATE INDEX "djangoapp_registration_user_id_776277c2" ON "djangoapp_registration" ("user_id");

CREATE TABLE "djangoapp_payment" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "amount" decimal NOT NULL, "method" varchar(12) NOT NULL, "reference" varchar(60) NOT NULL, "transaction_id" varchar(30) NOT NULL UNIQUE, "status" varchar(10) NOT NULL, "paid_at" datetime NOT NULL, "registration_id" bigint NOT NULL UNIQUE REFERENCES "djangoapp_registration" ("id") DEFERRABLE INITIALLY DEFERRED, CONSTRAINT "payment_amount_not_negative" CHECK ("amount" >= '0'));

CREATE TABLE "djangoapp_profile" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "photo" varchar(100) NOT NULL, "user_id" integer NOT NULL UNIQUE REFERENCES "auth_user" ("id") DEFERRABLE INITIALLY DEFERRED);
