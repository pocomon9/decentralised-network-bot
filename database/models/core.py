from datetime import datetime
from typing import Optional
from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database.models.base import Base, SoftDeleteMixin, TimestampMixin, new_uuid


class Role(Base, TimestampMixin):
    __tablename__ = "roles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)


class Permission(Base, TimestampMixin):
    __tablename__ = "permissions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    role_name: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    permission_key: Mapped[str] = mapped_column(String(128), nullable=False)

    __table_args__ = (UniqueConstraint("role_name", "permission_key", name="uq_role_perm"),)


class College(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "colleges"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    college_code: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    official_name: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    city: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    state: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    country: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    institution_type: Mapped[str] = mapped_column(String(64), default="University/College", nullable=False)
    verification_status: Mapped[str] = mapped_column(String(32), default="VERIFIED", nullable=False)
    branch_status: Mapped[str] = mapped_column(String(32), default="AVAILABLE", index=True, nullable=False)
    submitted_by_telegram_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)

    aliases: Mapped[list["CollegeAlias"]] = relationship(back_populates="college", cascade="all, delete-orphan")


class CollegeAlias(Base, TimestampMixin):
    __tablename__ = "college_aliases"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    college_id: Mapped[str] = mapped_column(ForeignKey("colleges.id", ondelete="CASCADE"), index=True, nullable=False)
    alias_name: Mapped[str] = mapped_column(String(255), nullable=False)
    normalized_alias: Mapped[str] = mapped_column(String(255), index=True, nullable=False)

    college: Mapped["College"] = relationship(back_populates="aliases")


class User(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    telegram_user_id: Mapped[int] = mapped_column(BigInteger, unique=True, index=True, nullable=False)
    telegram_username: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    member_id: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    referral_code: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    referred_by_user_id: Mapped[Optional[str]] = mapped_column(ForeignKey("users.id"), nullable=True)

    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    age: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    college_id: Mapped[Optional[str]] = mapped_column(ForeignKey("colleges.id"), index=True, nullable=True)
    college_name_raw: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    city: Mapped[str] = mapped_column(String(128), nullable=False)
    state: Mapped[str] = mapped_column(String(128), nullable=False)
    country: Mapped[str] = mapped_column(String(128), nullable=False)

    course: Mapped[str] = mapped_column(String(128), nullable=False)
    admission_year: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    graduation_year: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    academic_year: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    preferred_department: Mapped[str] = mapped_column(String(64), default="Campus Management", nullable=False)
    email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    role: Mapped[str] = mapped_column(String(64), default="Individual Member", index=True, nullable=False)
    assigned_region: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    notifications_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    email_notifications_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class MemberConsent(Base, TimestampMixin):
    __tablename__ = "member_consents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    policy_version: Mapped[str] = mapped_column(String(32), default="v1.0", nullable=False)
    consented: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    consented_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Skill(Base, TimestampMixin):
    __tablename__ = "skills"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    category: Mapped[str] = mapped_column(String(64), default="General", nullable=False)


class MemberSkill(Base, TimestampMixin):
    __tablename__ = "member_skills"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    skill_name: Mapped[str] = mapped_column(String(128), nullable=False)

    __table_args__ = (UniqueConstraint("user_id", "skill_name", name="uq_user_skill"),)


class Community(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "communities"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    community_code: Mapped[Optional[str]] = mapped_column(String(32), unique=True, index=True, nullable=True)
    college_id: Mapped[str] = mapped_column(ForeignKey("colleges.id"), index=True, nullable=False)
    creator_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    platform: Mapped[str] = mapped_column(String(32), default="Telegram", nullable=False)
    invite_link: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    show_invite_link_publicly: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    logo_file_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="PENDING_REVIEW", index=True, nullable=False)
    social_member_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    show_member_count: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    activities: Mapped[str] = mapped_column(Text, default="", nullable=False)
    projects: Mapped[str] = mapped_column(Text, default="", nullable=False)


class CommunityMembership(Base, TimestampMixin):
    __tablename__ = "community_memberships"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    community_id: Mapped[str] = mapped_column(ForeignKey("communities.id", ondelete="CASCADE"), index=True, nullable=False)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    role_name: Mapped[str] = mapped_column(String(64), default="Member", nullable=False)
    permissions_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="PENDING", index=True, nullable=False)  # PENDING | APPROVED | REJECTED | DISMISSED
    reviewed_by_user_id: Mapped[Optional[str]] = mapped_column(ForeignKey("users.id"), nullable=True)
    joined_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (UniqueConstraint("community_id", "user_id", name="uq_comm_user_membership"),)


class CommunityUpdate(Base, TimestampMixin):
    __tablename__ = "community_updates"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    community_id: Mapped[str] = mapped_column(ForeignKey("communities.id", ondelete="CASCADE"), index=True, nullable=False)
    author_user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)


class HackathonParticipant(Base, TimestampMixin):
    __tablename__ = "hackathon_participants"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True, index=True, nullable=False)
    community_id: Mapped[str] = mapped_column(ForeignKey("communities.id", ondelete="CASCADE"), index=True, nullable=False)
    hackathon_code: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    website_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    score: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class HackathonVote(Base, TimestampMixin):
    __tablename__ = "hackathon_votes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    voter_telegram_id: Mapped[int] = mapped_column(BigInteger, unique=True, index=True, nullable=False)
    voter_name: Mapped[str] = mapped_column(String(200), default="Telegram User", nullable=False)
    voter_user_id: Mapped[Optional[str]] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=True)
    participant_id: Mapped[str] = mapped_column(ForeignKey("hackathon_participants.id", ondelete="CASCADE"), index=True, nullable=False)


class Branch(Base, TimestampMixin):
    __tablename__ = "branches"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    college_id: Mapped[str] = mapped_column(ForeignKey("colleges.id"), index=True, nullable=False)
    community_id: Mapped[str] = mapped_column(ForeignKey("communities.id"), index=True, nullable=False)
    leader_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="CONFIRMED", index=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    confirmed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    ended_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index(
            "uq_active_confirmed_branch_per_college",
            "college_id",
            unique=True,
            sqlite_where=text("is_active = 1 AND status = 'CONFIRMED'"),
            postgresql_where=text("is_active = true AND status = 'CONFIRMED'"),
        ),
    )


class Application(Base, TimestampMixin):
    __tablename__ = "applications"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    college_id: Mapped[str] = mapped_column(ForeignKey("colleges.id"), index=True, nullable=False)
    community_id: Mapped[Optional[str]] = mapped_column(ForeignKey("communities.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="SUBMITTED", index=True, nullable=False)
    motivation: Mapped[str] = mapped_column(Text, default="", nullable=False)
    evidence_notes: Mapped[str] = mapped_column(Text, default="", nullable=False)
    reviewed_by_user_id: Mapped[Optional[str]] = mapped_column(ForeignKey("users.id"), nullable=True)
    review_reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class Referral(Base, TimestampMixin):
    __tablename__ = "referrals"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    referrer_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    referred_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), unique=True, nullable=False)
    referred_college_id: Mapped[Optional[str]] = mapped_column(ForeignKey("colleges.id"), index=True, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="REGISTERED", index=True, nullable=False)
    flag_reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    verified_by_user_id: Mapped[Optional[str]] = mapped_column(ForeignKey("users.id"), nullable=True)
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class ReferralReview(Base, TimestampMixin):
    __tablename__ = "referral_reviews"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    referral_id: Mapped[str] = mapped_column(ForeignKey("referrals.id", ondelete="CASCADE"), index=True, nullable=False)
    reviewer_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    decision: Mapped[str] = mapped_column(String(32), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)


class Department(Base, TimestampMixin):
    __tablename__ = "departments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)


class Team(Base, TimestampMixin):
    __tablename__ = "teams"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    community_id: Mapped[str] = mapped_column(ForeignKey("communities.id", ondelete="CASCADE"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    verification_status: Mapped[str] = mapped_column(String(32), default="PENDING", nullable=False)


class TeamMember(Base, TimestampMixin):
    __tablename__ = "team_members"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    team_id: Mapped[str] = mapped_column(ForeignKey("teams.id", ondelete="CASCADE"), index=True, nullable=False)
    user_id: Mapped[Optional[str]] = mapped_column(ForeignKey("users.id"), index=True, nullable=True)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    department_name: Mapped[str] = mapped_column(String(64), nullable=False)
    preferred_role: Mapped[str] = mapped_column(String(128), nullable=False)
    skills_summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    consent_recorded: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class PolicyVersion(Base, TimestampMixin):
    __tablename__ = "policy_versions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    section_key: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    version: Mapped[str] = mapped_column(String(32), default="1.0", nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class PolicyAcceptance(Base, TimestampMixin):
    __tablename__ = "policy_acceptances"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    policy_version_id: Mapped[str] = mapped_column(ForeignKey("policy_versions.id"), nullable=False)
    accepted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Opportunity(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "opportunities"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    category: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    eligibility: Mapped[str] = mapped_column(Text, default="All registered members", nullable=False)
    registration_info: Mapped[str] = mapped_column(Text, default="", nullable=False)
    start_date: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    end_date: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="UPCOMING", index=True, nullable=False)
    target_audience: Mapped[str] = mapped_column(String(64), default="ALL", nullable=False)
    created_by_user_id: Mapped[Optional[str]] = mapped_column(ForeignKey("users.id"), nullable=True)


class EventRegistration(Base, TimestampMixin):
    __tablename__ = "event_registrations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    opportunity_id: Mapped[str] = mapped_column(ForeignKey("opportunities.id", ondelete="CASCADE"), index=True, nullable=False)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="REGISTERED", nullable=False)

    __table_args__ = (UniqueConstraint("opportunity_id", "user_id", name="uq_opp_user"),)


class Announcement(Base, TimestampMixin):
    __tablename__ = "announcements"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    target_audience: Mapped[str] = mapped_column(String(64), default="ALL", nullable=False)
    target_value: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    is_restricted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sent_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_by_telegram_id: Mapped[int] = mapped_column(BigInteger, nullable=False)


class Notification(Base, TimestampMixin):
    __tablename__ = "notifications"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    delivery_status: Mapped[str] = mapped_column(String(32), default="PENDING", nullable=False)


class AdminUser(Base, TimestampMixin):
    __tablename__ = "admin_users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    telegram_user_id: Mapped[int] = mapped_column(BigInteger, unique=True, index=True, nullable=False)
    role_name: Mapped[str] = mapped_column(String(64), nullable=False)
    assigned_region: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Complaint(Base, TimestampMixin):
    __tablename__ = "complaints"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    reporter_user_id: Mapped[Optional[str]] = mapped_column(ForeignKey("users.id"), nullable=True)
    reporter_telegram_id: Mapped[int] = mapped_column(BigInteger, index=True, nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    is_confidential: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="OPEN", index=True, nullable=False)
    resolution_notes: Mapped[str] = mapped_column(Text, default="", nullable=False)
    assigned_admin_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)


class CommunityServiceApplication(Base, TimestampMixin):
    __tablename__ = "community_service_applications"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    community_id: Mapped[str] = mapped_column(ForeignKey("communities.id"), index=True, nullable=False)
    applicant_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    service_type: Mapped[str] = mapped_column(String(64), nullable=False)  # ADMIN_DASHBOARD | STUDENT_PORTAL
    status: Mapped[str] = mapped_column(String(32), default="PENDING_REVIEW", nullable=False)
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)


class AuditLog(Base, TimestampMixin):
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    actor_telegram_id: Mapped[int] = mapped_column(BigInteger, index=True, nullable=False)
    action: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    target_type: Mapped[str] = mapped_column(String(64), nullable=False)
    target_id: Mapped[str] = mapped_column(String(64), nullable=False)
    details: Mapped[str] = mapped_column(Text, default="", nullable=False)
